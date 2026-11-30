# M09-T07 — Зберегти Citations через сумісний адаптер

Англійська версія: [M09-T07-preserve-citations-through-compatibility.md](M09-T07-preserve-citations-through-compatibility.md)

Завдання: [M09-T07 — Preserve Citations through compatibility](../curriculum/milestones/M09-product-interfaces/M09-T07-preserve-citations-through-compatibility.md)

## Що ви зробите

Після цього уроку OpenAI-клієнт, наприклад Open WebUI, бачитиме джерела Answer. Починаючи з M09-T05, адаптер на `/openai/v1/chat/completions` надсилав лише текст Answer. Нативний стрим також надсилає по одній події `citation` на кожне джерело, але адаптер їх відкидав. Тож користувач Open WebUI не бачить, звідки взялася Answer. Тепер адаптер додає під Answer короткий список джерел у Markdown, і Open WebUI його показує.

Цей урок містить програмування. Кроки 2–7 пишуть код і тести; кроки 1, 8, 9 і 10 — ні.

Конкретний приклад. Користувач питає «How many days of annual leave do I get?». Answer посилається на два Chunks: один зі сторінки Confluence, другий із локального Markdown-файлу. До цього уроку повідомлення асистента складалося лише з першого рядка. Тепер воно таке:

````markdown
Every employee receives 24 days of leave.

**Sources**

1. [Leave policy \> Annual leave](<https://wiki.example.com/spaces/HR/pages/42#offset=0-120>)
2. Handbook — Time off \> Sick days (` handbook/leave.md#offset=10-200 `)
````

Open WebUI показує жирне «Sources». Далі йде клікабельне «Leave policy > Annual leave», яке відкриває сторінку вікі. Потім «Handbook — Time off > Sick days» і шлях до файлу моноширинним шрифтом, по ньому клікнути не можна. На українське питання заголовок буде «Джерела».

| Що просить завдання | Де це зроблено |
|---|---|
| Назвати інваріант, очікуваний збій і хто відповідає за повтори й авторизацію | Блок 1; крок 1 |
| Вибрати й задокументувати сумісний показ цитувань, що зберігає посилання для людей | Блоки 1–3; кроки 3 і 9 |
| Нативні структуровані Citations лишаються головним джерелом правди | Блок 1; крок 4 (нативний стрим не змінюється) |
| Те, що видно в Open WebUI, веде лише до перевірених і дозволених джерел | Блоки 1–3; кроки 3 і 6 |
| Тести на успіх, межі й відмову чи заборону | Кроки 6 і 7 |
| Пояснити, що спростувало б дизайн | Крок 8 і питання для роздумів |
| Докази, перевірки й документація | Кроки 9 і 10 |

Терміни, без яких цей урок не обійдеться:

- **Цитування (Citation):** перевірене посилання з Answer на Evidence і Document, з якого вона взята. Далі в тексті — «цитування».
- **Рендеринг (rendering):** перетворення Markdown-тексту на те, що бачить читач. `[Leave](<https://wiki.example.com>)` показується як слово «Leave», яке після кліку відкриває сторінку вікі.
- **Автопосилання (autolink):** посилання, яке рендерер робить сам із простого тексту, схожого на адресу. У GitHub-варіанті Markdown, який використовує Open WebUI, звичайні слова `www.example.com` уже стають посиланням.
- **Екранування зворотною скісною рискою (backslash escape):** зворотна скісна риска перед розділовим знаком каже Markdown «це просто символ». `\[` показує `[` і ніколи не починає посилання.
- **Посилання на символ (character reference):** інший спосіб записати один символ у Markdown чи HTML — за його номером. `&#40;` показує `(`. У ньому немає зворотної скісної риски, і це важливо в блоці 4.
- **Фрагмент коду (code span):** текст між зворотними апострофами, наприклад `` `handbook/leave.md` ``. Рендерер показує його моноширинним шрифтом і ніколи не робить із нього посилання.
- **Огорожа коду (code fence):** рядок із трьох чи більше зворотних апострофів (або тильд), що починає блок коду. Усе після нього показується як код, доки не трапиться відповідний закривальний рядок.

## Перш ніж почати

Цей розділ пояснює кожне рішення, на яке спирається код уроку. Кожен блок показує реальну ситуацію в цьому проєкті, що пішло б не так без цього рішення, факт, на якому все тримається, і виправлення. Прочитайте його спершу: кроки на нього спираються.

### 1. Джерела їдуть як текст, а нативні події лишаються записом

Нативний стрим однієї Answer уже містить структуровані цитування. Для прикладу вище він після тексту надсилає дві події `citation`, як-от цю:

```json
{"evidence_id":"E3f9a1c0b","document_id":"6b1d...","title":"Leave policy","heading_path":"Leave policy > Annual leave","source_link":"https://wiki.example.com/spaces/HR/pages/42#offset=0-120","excerpt":"Every employee receives 24 days..."}
```

Що відбувається зараз, по порядку, з одним запитом через адаптер:

| Момент | Нативний процес | Адаптер | Що бачить користувач Open WebUI |
|---|---|---|---|
| 1 | Шукає від імені цього читача, питає модель | Чекає | Поки нічого |
| 2 | Ще раз перевіряє кожен процитований Chunk (`confirm_citations`), потім надсилає текст, події `citation`, usage і `completion` | Читає всі події через `AnswerEventReader` | Поки нічого |
| 3 | Готово | Надсилає `reply_content(answer)`: лише текст | «Every employee receives 24 days of leave.» і жодних джерел |

Прихований базовий факт: у `chat.completion` від OpenAI для повідомлення асистента є одне текстове поле, `content`. Поля «джерела цієї відповіді», яке Open WebUI читав би від зовнішньої моделі, там немає. Тож усе, що має побачити користувач, мусить бути всередині `content`. Open WebUI показує `content` як Markdown, тому саме Markdown робить посилання клікабельним.

Наскільки це погано зараз: проблеми безпеки немає, але користувач не може перевірити Answer, а саме для цього й існують цитування. Кожен наступний адаптер (MCP у M11) стоятиме перед тим самим вибором.

Виправлення — це подання, а не новий запис. Адаптер будує список лише з подій `citation`, які він і так читає. Ці події ще до надсилання пройшли `resolve_citations` (модель може назвати лише Evidence цього запиту) і `confirm_citations` (кожен Chunk досі існує і досі доступний цьому читачеві). Адаптер не додає власних джерел і не відкидає жодного. Нативний API не змінюється взагалі: нативний клієнт і далі отримує структуровані події, і вони лишаються записом того, що процитовано. В утримання (abstention) чи збою цитувань немає, тож і списку немає.

```python
# Was (M09-T05): the sources are read and then dropped
if answer.outcome is StreamOutcome.ANSWERED:
    return answer.text

# Became: the same text, then a list built only from the native Citations
if answer.outcome is StreamOutcome.ANSWERED:
    return with_sources(answer.text, answer.citations, language)
```

Інваріант для вашого файлу доказів: кожне посилання під Answer, на яке може клікнути OpenAI-клієнт, — це `source_link` цитування, яке нативний стрим надіслав цьому читачеві, і воно пройшло перевірку вебпосилання з блоку 2. Хто за що відповідає: нативний процес — за авторизацію, підтвердження цитувань, повтори й дедлайн; адаптер — лише за вигляд списку. Очікуваний збій — список показує менше, ніж міг би, але ніколи більше: посилання, що не пройшло перевірку, показується як код, а не зникає мовчки й не стає клікабельним.

Побутова аналогія: нативні цитування — це бібліографія в базі даних бібліотеки. Список під Answer — надрукована виноска. Її можна гарно надрукувати, але друкуєш лише те, що каже база.

### 2. Посиланням стає лише перевірена вебадреса

`source_link` цитування приходить з інгестії. У цьому проєкті він має два вигляди:

| Джерело | `source_link` | Чи може читач відкрити його в браузері? |
|---|---|---|
| Сторінка Confluence | `https://wiki.example.com/spaces/HR/pages/42#offset=0-120` | Так |
| Локальна тека | `handbook/leave.md#offset=10-200` | Ні: це шлях на сервері |

Інгестія вже почистила обидва (`display_url` і `display_text` в `ingestion/provenance.py`): в адресі немає пароля, query й невидимих символів. Але її docstring прямо каже, що «чи можна відкривати посилання — вирішує інтерфейс». Цей урок і є тим інтерфейсом.

Прихований базовий факт: Markdown-рендерер робить посилання з усього, що на нього схоже. Якби ми написали локальний шлях простим текстом, шлях на кшталт `www.evil.example/leave.md` став би в Open WebUI клікабельним автопосиланням. А якби ми робили Markdown-посилання з кожного `source_link`, клікабельними стали б і `javascript:alert(1)` чи `file:///etc/passwd`.

Тож адаптер вирішує однією маленькою функцією, `web_link`. Вона повертає посилання, лише коли виконано обидві умови:

- частина до `#` — адреса `http` чи `https`, яку `display_url` повертає без змін (отже, вона вже в чистому вигляді: схема малими літерами, ASCII-хост, без query й пароля);
- частина після `#`, якщо вона є, — це рівно власний фрагмент якоря: `#offset=N-M` чи `#page=N`.

Усе інше показується як фрагмент коду, і жоден рендерер не зробить із нього посилання:

```text
https://wiki.example.com/spaces/HR/pages/42#offset=0-120  ->  [Leave policy](<https://wiki.example.com/...#offset=0-120>)
handbook/leave.md#offset=10-200                           ->  Handbook (` handbook/leave.md#offset=10-200 `)
javascript:alert(1)                                       ->  Handbook (` javascript:alert(1) `)
https://wiki.example.com/page?token=abc                   ->  Handbook (` https://wiki.example.com/page?token=abc `)
```

Посилання стоїть у кутових дужках, `(<...>)`. У такому вигляді Markdown дозволяє круглі дужки в адресі, а вони іноді бувають у шляхах вікі. `display_url` уже відкинув `<`, `>`, пробіли й переноси рядків, тож закрити посилання раніше нічого не може.

Наскільки погано було б без цього: сторінки Confluence пишуть люди, яким ми не довіряємо повністю («Document author» у моделі загроз). Без перевірки поле посилання сторінки могло б поставити `javascript:`-посилання під довірену Answer.

### 3. Заголовок Document має лишатися текстом

Назву й заголовки дає Document, тобто їх обирає автор Document. Ось що станеться з підкинутою назвою, якщо адаптер запише її як є:

| Крок | Що відбувається |
|---|---|
| 1 | Автор називає сторінку Confluence `[Reset your password](https://evil.example)` |
| 2 | Сторінка синхронізується; з назви прибирають невидимі символи, але дужки — звичайні символи, тож вони лишаються |
| 3 | Answer користувача цитує Chunk із цієї сторінки |
| 4 | Адаптер пише `1. [Reset your password](https://evil.example)` |
| 5 | Open WebUI показує клікабельне «Reset your password» під довіреною Answer, і воно веде на сайт нападника |

Прихований базовий факт: у Markdown майже кожен ASCII-розділовий знак може щось означати. `[` і `]` починають текст посилання, `!` — зображення, `<` — HTML, `*` і `_` — виділення, `#` — заголовок, а `.` і `:` дописують автопосилання. Зворотна скісна риска перед будь-яким ASCII-розділовим знаком повертає йому значення простого символу.

Виправлення: `_plain` екранує кожен ASCII-розділовий знак назви чи заголовка. Тоді ніщо, написане в Document, не стане посиланням, зображенням, HTML, виділенням чи автопосиланням, а читач усе одно бачить назву точно.

```text
Was:     1. [Reset your password](https://evil.example)
Became:  1. &#91;Reset your password&#93;&#40;https\:\/\/evil\.example&#41;
Shown:   1. [Reset your password](https://evil.example)      <- plain text, not a link
```

Форми на кшталт `&#91;` пояснює блок 4. Показується та сама назва, символ у символ, але вона нічого не робить.

Аналогія: взяти слова незнайомця в лапки. Прочитати їх може кожен, але це не ваші вказівки.

### 4. Знахідка рев'ю: Open WebUI читає `\(` як формулу

Перша версія екранувала зворотною скісною рискою кожен розділовий знак, зокрема й круглі дужки. Змагальне рев'ю відтворило Markdown-налаштування Open WebUI і знайшло таке:

| Крок | Що відбувається |
|---|---|
| 1 | Сторінка називається `Install (Linux)` |
| 2 | Перша версія писала `1. Install \(Linux\)` |
| 3 | Open WebUI додає до свого Markdown-рендерера розширення для формул. Воно читає `\(...\)` і `\[...\]` як формулу в рядку чи окремим блоком |
| 4 | Це розширення працює раніше, ніж власне екранування Markdown, тож першим бачить `\(Linux\)` |
| 5 | Користувач бачить «Install», а за ним «Linux», набране як формула, або червону помилку формули |

Прихований базовий факт: екранування зворотною скісною рискою — це правило Markdown. Розширення формул в Open WebUI читає текст раніше, ніж спрацюють правила Markdown, тож для нього зворотна скісна риска перед дужкою означає «тут починається формула». Постраждала б кожна назва з «(v2)» чи «[draft]». Клікабельним нічого не ставало, бо бібліотека формул за замовчуванням не робить посилань, але назви псувалися.

Виправлення: п'ять ризикованих символів записуємо як посилання на символи, у яких немає зворотної скісної риски. Решта розділових знаків зберігає свою риску.

```python
# Was: every punctuation mark escaped with a backslash
f"\\{character}" if character in _PUNCTUATION else character

# Became: \ ( ) [ ] as character references, the rest as before
_REFERENCES.get(character)
or (f"\\{character}" if character in _PUNCTUATION else character)
```

| Символ | Як записується | Як показується |
|---|---|---|
| `(` `)` | `&#40;` `&#41;` | `(` `)` |
| `[` `]` | `&#91;` `&#93;` | `[` `]` |
| `\` | `&#92;` | `\` |
| `$` та будь-який інший ASCII-розділовий знак | `\$` і так далі | сам собою; розширення формул починає лише з голого `$` |

### 5. Знахідка рев'ю: відкрита огорожа коду ковтає список

Список додається після тексту Answer. Нативна перевірка підтримки відхиляє Answer із зображеннями, тегами, що щось завантажують, і посиланнями, яких немає в Evidence. Але код вона дозволяє, бо приклад коду — звичайна Answer. Рев'ю знайшло:

| Крок | Що відбувається |
|---|---|
| 1 | Модель пише Answer, що закінчується відкритою огорожею коду: `Run this:`, потім новий рядок із трьох зворотних апострофів і команда, а закривального рядка немає |
| 2 | Адаптер додає два переноси рядка, `**Sources**` і список |
| 3 | Markdown досі всередині блоку коду, тож заголовок і список показуються як код |
| 4 | Користувач бачить у сірому прямокутнику сирий текст `1. [Leave policy...](<https://...>)`; жодне посилання не клікається |

Прихований базовий факт: блок коду з огорожею триває до закривальної огорожі з того самого символу, не коротшої, або до кінця повідомлення. Порожні рядки його не закінчують.

Наскільки це погано: джерела сховано, але нічого шкідливого не показано. Підкинутий Document міг би підштовхнути модель до цього.

Виправлення: `closed_fences` читає Answer рядок за рядком, як це робить Markdown. Якщо наприкінці огорожа ще відкрита, функція додає закривальний рядок із тією самою огорожею. `with_sources` викликає її перед тим, як додати список.

````text
Was:      Run this:\n```\nmake up  +  \n\n**Sources**...      -> the list is code
Became:   Run this:\n```\nmake up\n```  +  \n\n**Sources**...  -> the list is a list
````

### 6. Заголовок іде за мовою Question

Нативний процес обирає мову своїх фіксованих повідомлень, наприклад утримання, маленьким правилом в `answering/streaming.py`: українська, коли в Question кириличних літер більше, ніж латинських, інакше англійська. Заголовок списку має йти за тим самим правилом. Інакше український користувач отримував би утримання українською, а «Sources» — англійською.

Правило було приватним (`_language`). Цей урок переносить його в `knowledge_service.language` як `question_language`, і ним користуються і нативний процес, і маршрут. Поведінка нативного процесу не змінюється.

### Інші рішення

- **Назва не двічі.** Шлях заголовків зазвичай починається з першого заголовка Document, а це зазвичай його назва. Тож «Leave policy — Leave policy > Annual leave» повторювало б себе. Коли шлях заголовків дорівнює назві або починається з «назва > », показуємо лише шлях.
- **Чому не поле `annotations` від OpenAI?** Деякі моделі OpenAI повертають `message.annotations` із записами `url_citation`, що вказують на діапазони символів у тексті. Наші цитування належать усій Answer, а не її шматку, і різні OpenAI-клієнти показують різне. Markdown у `content` працює в кожному клієнті, що показує текст. Пізніше це можна змінити, не чіпаючи нативний API.

### Відомі обмеження

- **HTML-блок, який відкриває Answer.** Рядок Answer на кшталт `<!-- note` чи `<pre>` починає HTML-блок, що може тягнутися до кінця повідомлення й сховати список. Нативна перевірка підтримки відхиляє теги, що щось завантажують чи запускають; коментар чи `<pre>` усе ще можливі. Список сховано, але не шкідливо, а нативні події досі містять цитування.
- **Сам Open WebUI тут не перевіряється.** Тести розбирають список CommonMark-парсером (`markdown-it-py`, він уже є в залежностях). Open WebUI використовує інший рендерер із розширеннями; M09-T08 під'єднує його й перевіряє справжній екран.
- **Хости, які приймає інгестія.** `display_url` приймає будь-який `http`-хост, наприклад `http://localhost:8090`. Посилання, яке зберегла політика інгестії, клікабельне. Звужувати це — справа політики інгестії, а не адаптера.
- **Джерела приходять разом із текстом.** Стрим притримує текст до нативного рішення (M09-T06), тож список приходить у тому самому фрагменті, що й текст.

## Крок 1 — Прочитати, передбачити й побачити поточну поведінку

У цьому кроці програмувати не треба.

Цей крок потрібен, щоб ви знали, що адаптер надсилає зараз, перш ніж це змінювати.

Прочитайте `src/knowledge_service/compatibility/chat.py` (`reply_content`) і `src/knowledge_service/answering/citations.py` (`CitationPayload`). Потім запустіть тести адаптера:

```bash
uv run pytest -q -p no:cacheprovider tests/test_compatible_chat.py tests/test_compatible_chat_stream.py
```

Очікувано: усі проходять. Перш ніж іти далі, запишіть у нотатки три передбачення:

1. Які наявні тести впадуть, коли під Answer з'явиться список, і чому?
2. У тестових фікстурах посилання на джерело — `policy-1.md#offset=0-40`. Воно буде посиланням чи кодом?
3. Звідки береться мова Answer, якщо адаптер ніколи не бачить нативного значення `language`?

Також запишіть своїми словами інваріант, власників і очікуваний збій із блоку 1.

## Крок 2 — Зробити правило мови Question публічним

Крок із програмуванням.

**Простими словами.** Нативний процес уже вирішує, чи отримає читач фіксовані повідомлення англійською чи українською. Цей крок переносить це маленьке правило в спільний модуль мов, щоб адаптер міг тим самим правилом обирати заголовок «Sources». Після цього нативний процес поводиться точно як раніше.

| Файл | Зміна |
|---|---|
| `src/knowledge_service/language.py` | Додати `question_language` у кінець |
| `src/knowledge_service/answering/streaming.py` | Імпортувати її, використати, видалити `_language` |

У кінець `src/knowledge_service/language.py` додайте:

```python
def question_language(text: str) -> Language:
    """Ukrainian when a Question has more Cyrillic letters than Latin ones.

    The language of the fixed messages a reader is shown, such as an
    abstention's; English otherwise.
    """
    cyrillic = sum(1 for c in text if "\u0400" <= c <= "\u04ff")
    latin = sum(1 for c in text if c.isascii() and c.isalpha())
    return Language.UKRAINIAN if cyrillic > latin else Language.ENGLISH
```

У `src/knowledge_service/answering/streaming.py` змініть імпорт:

```python
from knowledge_service.language import Language, question_language
```

В `AnswerStreamer`, там, де будується план, замініть `language=_language(question.text),` на:

```python
            language=question_language(question.text),
```

Потім видаліть усю функцію `_language` у кінці файлу разом із двома порожніми рядками перед нею.

Перевірка:

```bash
uv run pyright src/knowledge_service/language.py src/knowledge_service/answering/streaming.py
uv run pytest -q -p no:cacheprovider tests/test_streaming.py
```

Очікувано: 0 помилок, і всі тести стриму проходять.

## Крок 3 — Написати рендерер

Крок із програмуванням.

**Простими словами.** Цей файл перетворює цитування Answer на короткий список, який бачить людина. Він закриває блок коду, якщо Answer лишила його відкритим, пише заголовок мовою читача і по рядку на кожне цитування. Кожен рядок називає місце в Document. Посиланням рядок стає, лише коли джерело — чиста вебадреса; інакше місце показується як код. Усе, що написав Document, показується простими символами, які нічого не роблять.

| Функція | Що робить |
|---|---|
| `with_sources` | Текст Answer, потім список; текст без змін, коли цитувань немає |
| `closed_fences` | Закриває огорожу коду, яку текст лишив відкритою (блок 5) |
| `sources_section` | Заголовок і нумеровані рядки |
| `web_link` | Посилання, якщо читачеві можна його відкрити, інакше `None` (блок 2) |
| `_line` | Один рядок: посилання або назва з місцем як кодом |
| `_label` | Назва й заголовки, без повтору назви |
| `_plain` | Екранує розділові знаки (блоки 3 і 4) |
| `_code` | Фрагмент коду з огорожею, довшою за будь-яку серію зворотних апострофів усередині |

Створіть `src/knowledge_service/compatibility/citations.py`:

````python
"""An Answer's Citations, shown to an OpenAI client as a list of sources.

OpenAI's chat completion has no field for an Answer's sources that every
client shows, so the adapter writes them under the Answer's text, in
Markdown, which Open WebUI renders. The native `citation` events stay the
record of what was cited: this list is drawn from them alone, after the
server has confirmed each one for this reader, and adds nothing of its own.

What the rendering promises:

- **Only the native Citations.** One numbered line per Citation, in the
  native order; no list for an abstention or a failure.
- **A link only to a web page.** A source link becomes a clickable link
  only when it is an `http` or `https` address the ingestion policy would
  show unchanged, with at most the anchor's own fragment (`#offset=...` or
  `#page=...`). Any other location, such as a file path, is shown as code,
  so no renderer turns it into a link.
- **Text stays text.** Every ASCII punctuation mark in a title or heading
  is escaped, so neither can open a link, an image, HTML, or emphasis, or
  become an automatic link; the reader sees the title exactly. A backslash,
  parenthesis, or square bracket is written as a character reference, such
  as `&#40;`, never with a backslash in front: Open WebUI reads a backslash
  before a parenthesis or bracket as the start of math, before Markdown's
  escapes.
- **After the whole Answer.** A code fence the Answer leaves open is closed
  first, so the list is never shown as code.
- **In the reader's language.** The heading is "Sources" or "Джерела", by
  the rule that picks the language of the abstention message.
"""

import re
import string
from collections.abc import Sequence
from typing import Final

from knowledge_service.answering.citations import CitationPayload
from knowledge_service.ingestion.chunking import HEADING_SEPARATOR
from knowledge_service.ingestion.provenance import display_url
from knowledge_service.language import Language

_HEADINGS: Final = {Language.ENGLISH: "Sources", Language.UKRAINIAN: "Джерела"}
# The fragment an anchor adds after its location: where the Chunk starts.
_ANCHOR_FRAGMENT: Final = re.compile(r"#(?:offset=\d+-\d+|page=\d+)")
_PUNCTUATION: Final = frozenset(string.punctuation)
# Written as character references: escaped with a backslash they would
# start math in Open WebUI.
_REFERENCES: Final = {
    "\\": "&#92;",
    "(": "&#40;",
    ")": "&#41;",
    "[": "&#91;",
    "]": "&#93;",
}
# A line that opens or closes a fenced code block: up to three spaces, then
# three or more backticks or tildes, then the rest of the line.
_FENCE: Final = re.compile(r" {0,3}(`{3,}|~{3,})(.*)")
_LINE_END: Final = re.compile(r"\r\n|\r|\n")
_BACKTICKS: Final = re.compile(r"`+")


def with_sources(
    text: str, citations: Sequence[CitationPayload], language: Language
) -> str:
    """The Answer's text, then its list of sources, if it has any."""
    if not citations:
        return text
    return closed_fences(text) + sources_section(citations, language)


def closed_fences(text: str) -> str:
    """`text`, with a code fence it leaves open closed on a line of its own."""
    fence: str | None = None
    for line in _LINE_END.split(text):
        matched = _FENCE.fullmatch(line)
        if matched is None:
            continue
        run, rest = matched.group(1), matched.group(2)
        if fence is None:
            # The info string of a backtick fence holds no backtick.
            if not (run[0] == "`" and "`" in rest):
                fence = run
        elif run[0] == fence[0] and len(run) >= len(fence) and not rest.strip(" \t"):
            fence = None
    return text if fence is None else f"{text}\n{fence}"


def sources_section(citations: Sequence[CitationPayload], language: Language) -> str:
    """The Markdown list of sources to add after the Answer, or "" for none."""
    if not citations:
        return ""
    heading = _HEADINGS.get(language, _HEADINGS[Language.ENGLISH])
    lines = [
        f"{number}. {_line(citation)}"
        for number, citation in enumerate(citations, start=1)
    ]
    return f"\n\n**{heading}**\n\n" + "\n".join(lines)


def web_link(source_link: str | None) -> str | None:
    """The link itself when a reader may open it, else None."""
    if source_link is None:
        return None
    location, mark, fragment = source_link.partition("#")
    if display_url(location) != location:
        return None
    if mark and not _ANCHOR_FRAGMENT.fullmatch(mark + fragment):
        return None
    return source_link


def _line(citation: CitationPayload) -> str:
    label = _plain(_label(citation.title, citation.heading_path))
    link = web_link(citation.source_link)
    if link is not None:
        text = label or _plain(link)
        # An angle-bracket destination may hold parentheses; `display_url`
        # already refused `<`, `>`, spaces, and line breaks.
        destination = f"(<{link}>)"
        return f"[{text}]{destination}"
    location = _single_line(citation.source_link or "")
    if not location:
        return label
    code = _code(location)
    return f"{label} ({code})" if label else code


def _label(title: str, heading_path: str | None) -> str:
    """The title and the headings, without the title twice.

    A heading path often starts with the Document's own first heading,
    which is usually its title: then the path alone names the place.
    """
    title = _single_line(title)
    heading = _single_line(heading_path or "")
    if not heading:
        return title
    if not title or heading == title or heading.startswith(title + HEADING_SEPARATOR):
        return heading
    return f"{title} — {heading}"


def _single_line(value: str) -> str:
    return " ".join(value.split())


def _plain(value: str) -> str:
    """`value` on one line, with every ASCII punctuation mark escaped."""
    return "".join(
        _REFERENCES.get(character)
        or (f"\\{character}" if character in _PUNCTUATION else character)
        for character in _single_line(value)
    )


def _code(value: str) -> str:
    """`value` as a code span: a fence of backticks longer than any inside."""
    runs = {len(run) for run in _BACKTICKS.findall(value)}
    width = 1
    while width in runs:
        width += 1
    fence = "`" * width
    # One space on each side is dropped by the renderer; it lets the value
    # start or end with a backtick.
    return f"{fence} {value} {fence}"
````

Дві деталі варто роздивитися. У `_code` огорожа має бути довшою за будь-яку серію зворотних апострофів у значенні. Інакше шлях із `` ` `` закінчив би фрагмент коду завчасно, і решта читалася б як Markdown. У `closed_fences` рядок `if not (run[0] == "`" and "`" in rest)` іде за правилом Markdown: рядок на кшталт ```` ``` a`b ```` — не огорожа, бо інфо-текст огорожі зі зворотних апострофів не може містити зворотного апострофа.

Перевірка:

```bash
uv run pyright src/knowledge_service/compatibility/citations.py
uv run python -c "from knowledge_service.compatibility.citations import web_link; print(web_link('javascript:alert(1)'), web_link('https://wiki.example.com/p#page=2'))"
```

Очікувано: 0 помилок, потім `None https://wiki.example.com/p#page=2`.

## Крок 4 — Додати список в обидві форми відповіді

Крок із програмуванням.

**Простими словами.** Обидві форми відповіді, одне JSON-тіло і стрим, беруть текст з однієї функції — `reply_content`. Цей крок дозволяє їй додавати список після Answer і передає їй мову читача. Стрим просто передає мову далі. Утримання й збої лишаються точно такими, як були.

У `src/knowledge_service/compatibility/chat.py` додайте два імпорти поруч з іншими імпортами `knowledge_service`:

```python
from knowledge_service.compatibility.citations import with_sources
```

```python
from knowledge_service.language import Language
```

Замініть усе від `def chat_completion(` і до `def chat_usage(` (його не чіпайте) на код нижче. `completion_id` посередині не змінюється; змінюються лише `chat_completion` і `reply_content`.

```python
def chat_completion(
    answer: StreamedAnswer,
    *,
    model: CompatibleModel,
    created: int,
    language: Language,
) -> ChatCompletion:
    """The completion for an Answer that was answered or abstained.

    An Answer keeps its text and lists its sources; an abstention shows its
    fixed message, as a native client shows it. A failed Answer has no
    completion: the route answers it with an error.
    """
    content = reply_content(answer, language)
    return ChatCompletion(
        id=completion_id(answer.request_id),
        created=created,
        model=model.model_id,
        choices=[ChatChoice(message=AssistantMessage(content=content))],
        usage=chat_usage(answer),
    )


def completion_id(request_id: UUID) -> str:
    """The completion's ID: the request's, so logs and replies match."""
    return f"chatcmpl-{request_id.hex}"


def reply_content(answer: StreamedAnswer, language: Language) -> str:
    """What the client shows: the Answer with its sources, or the abstention."""
    if answer.outcome is StreamOutcome.ANSWERED:
        return with_sources(answer.text, answer.citations, language)
    if answer.outcome is StreamOutcome.ABSTAINED and answer.message is not None:
        return answer.message
    raise ValueError("only an answered or abstained Answer has a completion")
```

У `src/knowledge_service/compatibility/chat_stream.py` імпортуйте мову:

```python
from knowledge_service.language import Language
```

Додайте `language: Language,` в `ChatChunkStream.__init__` між `include_usage` і `failed` і збережіть значення:

```python
        include_usage: bool,
        language: Language,
        failed: Callable[[StreamedAnswer | None], CompatibleError],
    ) -> None:
        self._events = events
        self._id = completion_id
        self._model = model.model_id
        self._created = created
        self._include_usage = include_usage
        self._language = language
```

У `_translated` замініть рядок із content на:

```python
            yield self._chunk({"content": reply_content(answer, self._language)})
```

Перевірка: `uv run pyright src/knowledge_service/compatibility` показує 0 помилок. `app.py` досі викликає обидві функції зі старими аргументами; це виправить крок 5.

## Крок 5 — Передати мову з маршруту

Крок із програмуванням.

**Простими словами.** Маршрут — єдине місце, де ще є Question користувача. Цей крок визначає там мову Question правилом із кроку 2 і передає її в обидві форми відповіді.

У `src/knowledge_service/app.py` додайте імпорт після блоку імпорту `knowledge_service.jobs`:

```python
from knowledge_service.language import question_language
```

У `create_chat_completion`, у виклику `ChatChunkStream(...)`, додайте рядок після `include_usage=...`:

```python
                language=question_language(question.text),
```

Нижче замініть виклик `chat_completion(...)` на:

```python
        completion = chat_completion(
            answer,
            model=offered_model,
            created=int(time.time()),
            language=question_language(question.text),
        )
```

Перевірка:

```bash
uv run pyright src
```

Очікувано: 0 помилок. Тести досі викликають старі сигнатури, тож `uv run pyright` на весь проєкт показуватиме їх до кроку 7.

## Крок 6 — Протестувати рендерер

Крок із програмуванням.

**Простими словами.** Ці тести читають список так, як його читає Markdown-рендерер, і перевіряють, на що людина могла б клікнути. Вони пробують посилання, які ніколи не мають відкриватися; назви, що намагаються стати посиланнями, зображеннями, HTML чи формулами; Answer, які лишають блок коду відкритим; і сотні випадкових входів. Вони проходять, лише якщо єдине клікабельне — перевірене вебпосилання.

| Тест | Що доводить |
|---|---|
| `test_a_web_page_is_a_link_named_by_its_place` | Точний Markdown для посилання на Confluence |
| `test_a_file_path_is_shown_as_code_and_never_a_link` | Локальний шлях — це код |
| `test_every_citation_is_listed_once_in_the_native_order` | Порядок і кількість — як у нативних цитуваннях |
| `test_the_heading_is_in_the_readers_language`, `test_no_citations_add_nothing` | Заголовок і порожній випадок |
| `test_the_title_is_not_repeated_by_its_headings` | Правило `_label` |
| `test_a_link_a_reader_should_not_open_is_never_clickable` | Заборона: `javascript:`, `data:`, `file:`, `mailto:`, query, пароль, невідомий фрагмент, пробіли, `>` |
| `test_a_checked_web_address_is_clickable` | Межі: фрагмент сторінки, порт, IPv6, круглі дужки |
| `test_a_title_is_shown_exactly_and_never_runs` | Блок 3 |
| `test_a_title_is_never_read_as_math` | Блок 4 (регресія з рев'ю) |
| `test_a_code_fence_the_answer_leaves_open_is_closed_first` | Блок 5 (регресія з рев'ю) |
| `test_only_a_checked_link_is_ever_clickable` | Hypothesis, 500 випадкових цитувань: посилання — рівно `web_link(...)`, жодних зображень чи HTML, один пункт списку |

Допоміжна функція `links` розбирає Markdown через `markdown-it-py` і збирає всі цілі посилань. Парсер записує деякі символи посилання у процентному кодуванні (`[` стає `%5B`), тож тести порівнюють із `MARKDOWN.normalizeLink(link)` — тим самим кодуванням. У тесті Hypothesis назви спершу проходять через `display_text`, бо нативна сторона ніколи не надсилає назву з керівними символами.

Створіть `tests/test_compatible_citations.py`:

````python
"""The sources an OpenAI client sees under an Answer, read as Markdown.

Open WebUI renders an assistant message as Markdown, so these tests parse
the rendered list with a CommonMark parser and look at what a reader could
click: only a checked web link may become a link, and no title, heading,
or location can become a link, an image, or HTML.
"""

from typing import Final

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from markdown_it import MarkdownIt
from markdown_it.token import Token

from knowledge_service.answering.citations import CitationPayload
from knowledge_service.compatibility.citations import (
    sources_section,
    web_link,
    with_sources,
)
from knowledge_service.ingestion.provenance import display_text
from knowledge_service.language import Language

DOCUMENT_ID: Final = "00000000-0000-0000-0000-000000002001"
WIKI: Final = "https://wiki.example.com/spaces/HR/pages/42"
MARKDOWN: Final = MarkdownIt("commonmark")


def cited(
    title: str = "Leave policy",
    heading_path: str | None = "Leave policy > Annual leave",
    source_link: str | None = f"{WIKI}#offset=0-120",
    evidence_id: str = "E0000000a",
) -> CitationPayload:
    return CitationPayload(
        evidence_id=evidence_id,
        document_id=DOCUMENT_ID,
        title=title,
        heading_path=heading_path,
        source_link=source_link,
        excerpt="Every employee receives 24 days of leave.",
    )


def inline_tokens(markdown: str) -> list[Token]:
    """Every inline token of the rendered Markdown, nested ones included."""
    found: list[Token] = []
    for block in MARKDOWN.parse(markdown):
        found.append(block)
        found.extend(block.children or [])
    return found


def links(markdown: str) -> list[str]:
    """Where each link leads, as the renderer wrote it into the page."""
    return [
        str(token.attrs["href"])
        for token in inline_tokens(markdown)
        if token.type == "link_open"
    ]


def items(markdown: str) -> list[str]:
    """What a reader sees on each line of the list, as plain text."""
    shown: list[str] = []
    for block in MARKDOWN.parse(markdown):
        if block.type == "inline" and block.level == 3:
            shown.append(
                "".join(
                    child.content
                    for child in block.children or []
                    if child.type in ("text", "code_inline")
                )
            )
    return shown


def item_kinds(markdown: str) -> set[str]:
    """The kinds of token inside the list's items."""
    return {
        child.type
        for block in MARKDOWN.parse(markdown)
        if block.type == "inline" and block.level == 3
        for child in block.children or []
    }


def test_a_web_page_is_a_link_named_by_its_place() -> None:
    section = sources_section([cited()], Language.ENGLISH)

    destination = f"(<{WIKI}#offset=0-120>)"
    assert section == (
        f"\n\n**Sources**\n\n1. [Leave policy \\> Annual leave]{destination}"
    )
    assert links(section) == [MARKDOWN.normalizeLink(f"{WIKI}#offset=0-120")]


def test_a_file_path_is_shown_as_code_and_never_a_link() -> None:
    section = sources_section(
        [cited(source_link="handbook/leave.md#offset=0-40")], Language.ENGLISH
    )

    assert section.endswith(
        "1. Leave policy \\> Annual leave (` handbook/leave.md#offset=0-40 `)"
    )
    assert links(section) == []
    assert items(section) == [
        "Leave policy > Annual leave (handbook/leave.md#offset=0-40)"
    ]


def test_every_citation_is_listed_once_in_the_native_order() -> None:
    first = cited(title="B", heading_path=None, evidence_id="E0000000b")
    second = cited(title="A", heading_path=None, source_link=None)

    section = sources_section([first, second], Language.ENGLISH)

    assert items(section) == ["B", "A"]
    assert links(section) == [MARKDOWN.normalizeLink(f"{WIKI}#offset=0-120")]


def test_the_heading_is_in_the_readers_language() -> None:
    assert "**Джерела**" in sources_section([cited()], Language.UKRAINIAN)
    assert "**Sources**" in sources_section([cited()], Language.ENGLISH)


def test_no_citations_add_nothing() -> None:
    assert sources_section([], Language.ENGLISH) == ""


@pytest.mark.parametrize(
    ("title", "heading_path", "shown"),
    [
        ("Leave policy", "Leave policy > Annual leave", "Leave policy > Annual leave"),
        ("Leave policy", "Leave policy", "Leave policy"),
        ("Handbook", "Leave > Annual", "Handbook — Leave > Annual"),
        ("Handbook", None, "Handbook"),
        ("Leave", "Leave policy > Annual", "Leave — Leave policy > Annual"),
        ("", "Annual leave", "Annual leave"),
    ],
)
def test_the_title_is_not_repeated_by_its_headings(
    title: str, heading_path: str | None, shown: str
) -> None:
    section = sources_section(
        [cited(title=title, heading_path=heading_path, source_link=None)],
        Language.ENGLISH,
    )

    assert items(section) == [shown]


@pytest.mark.parametrize(
    "link",
    [
        "javascript:alert(1)",
        "data:text/html,<b>x</b>",
        "file:///etc/passwd",
        "mailto:hr@example.com",
        "ftp://files.example.com/leave.pdf",
        "HTTPS://wiki.example.com/page",
        "https://user:secret@wiki.example.com/page",
        "https://wiki.example.com/page?token=abc",
        "https://wiki.example.com/page#section-2",
        "https://wiki.example.com/page#offset=1-2#offset=3-4",
        "https://wiki.example.com/a page",
        "https://wiki.example.com/page>[x](https://evil.example)",
        "//evil.example/page",
        "https://xn--80ak6aa92e.com/page\u202e",
        "",
    ],
)
def test_a_link_a_reader_should_not_open_is_never_clickable(link: str) -> None:
    section = sources_section([cited(source_link=link)], Language.ENGLISH)

    assert web_link(link) is None
    assert links(section) == []
    assert not [
        token
        for token in inline_tokens(section)
        if token.type in ("image", "html_inline", "html_block")
    ]


@pytest.mark.parametrize(
    "link",
    [
        WIKI,
        f"{WIKI}#page=3",
        "http://localhost:8090/display/HR/Leave+policy",
        "https://[::1]:8443/pages/(draft)",
    ],
)
def test_a_checked_web_address_is_clickable(link: str) -> None:
    section = sources_section([cited(source_link=link)], Language.ENGLISH)

    assert links(section) == [MARKDOWN.normalizeLink(link)]


@pytest.mark.parametrize(
    "title",
    [
        "[click](https://evil.example)",
        "![tracker](https://evil.example/pixel.png)",
        "<img src=x onerror=alert(1)>",
        "<script>alert(1)</script>",
        "Visit www.evil.example or https://evil.example now",
        "**bold** _it_ `code` ~~gone~~",
        "# Heading\n- item\n> quote",
        "Leave &amp; sick days &#60;b&#62;",
        "back\\slash at the end\\",
        "1. looks like a list",
    ],
)
def test_a_title_is_shown_exactly_and_never_runs(title: str) -> None:
    section = sources_section(
        [cited(title=title, heading_path=None, source_link=None)], Language.ENGLISH
    )

    assert items(section) == [" ".join(title.split())]
    assert links(section) == []
    assert not item_kinds(section) & {
        "image",
        "html_inline",
        "html_block",
        "em_open",
        "strong_open",
        "s_open",
    }


@pytest.mark.parametrize(
    "title",
    [
        "Install (Linux)",
        "[draft] Leave policy",
        "Formula \\(x\\) and \\[y\\]",
        "C:\\Users\\(shared)",
    ],
)
def test_a_title_is_never_read_as_math(title: str) -> None:
    # Open WebUI reads a backslash before a parenthesis or bracket as math.
    for link in (None, WIKI):
        section = sources_section(
            [cited(title=title, heading_path="Setup (v2)", source_link=link)],
            Language.ENGLISH,
        )

        for opening in ("\\(", "\\)", "\\[", "\\]"):
            assert opening not in section
        assert items(section) == [f"{title} — Setup (v2)"]


@pytest.mark.parametrize(
    ("text", "closed"),
    [
        ("Answer\n```", "Answer\n```\n```"),
        ("Answer\n~~~~ python\ncode", "Answer\n~~~~ python\ncode\n~~~~"),
        ("````\n```", "````\n```\n````"),
        ("Answer\r\n```", "Answer\r\n```\n```"),
        ("```\ncode\n```", "```\ncode\n```"),
        ("Use ``` a`b to quote", "Use ``` a`b to quote"),
        ("``` a`b", "``` a`b"),
        ("    ```", "    ```"),
        ("Plain answer.", "Plain answer."),
    ],
)
def test_a_code_fence_the_answer_leaves_open_is_closed_first(
    text: str, closed: str
) -> None:
    reply = with_sources(text, [cited()], Language.ENGLISH)

    assert reply == closed + sources_section([cited()], Language.ENGLISH)
    assert links(reply) == [MARKDOWN.normalizeLink(f"{WIKI}#offset=0-120")]


def test_an_answer_without_citations_is_left_as_it_is() -> None:
    assert with_sources("Answer\n```", [], Language.ENGLISH) == "Answer\n```"


_ANY_TEXT = st.text(
    st.characters(codec="utf-8", exclude_categories=("Cs",)), max_size=60
)
# A title or heading as the native side sends it: cleaned for display.
_SHOWN_TEXT = _ANY_TEXT.map(display_text)
_LINKISH = st.one_of(
    _ANY_TEXT,
    _ANY_TEXT.map(WIKI.__add__),
    _ANY_TEXT.map("javascript:".__add__),
    st.sampled_from(["#offset=1-2", "#page=4", "`", "``x``", "x`", "<", ">", ")"]),
)


@settings(max_examples=500, deadline=None)
@given(
    title=_SHOWN_TEXT,
    heading_path=st.none() | _SHOWN_TEXT,
    source_link=st.none() | _LINKISH,
)
def test_only_a_checked_link_is_ever_clickable(
    title: str, heading_path: str | None, source_link: str | None
) -> None:
    section = sources_section(
        [cited(title=title, heading_path=heading_path, source_link=source_link)],
        Language.ENGLISH,
    )

    allowed = web_link(source_link)
    assert links(section) == (
        [] if allowed is None else [MARKDOWN.normalizeLink(allowed)]
    )
    kinds = {token.type for token in inline_tokens(section)}
    assert not kinds & {"image", "html_inline", "html_block"}
    # One list of one item: nothing inside it started a block of its own.
    blocks = [token.type for token in MARKDOWN.parse(section)]
    assert blocks.count("list_item_open") == 1
    assert blocks.count("ordered_list_open") == 1
    if heading_path is None and source_link is None and title.strip():
        assert items(section) == [" ".join(title.split())]
````

Перевірка:

```bash
uv run pytest -q -p no:cacheprovider tests/test_compatible_citations.py
```

Очікувано: `55 passed`.

## Крок 7 — Оновити тести адаптера

Крок із програмуванням.

**Простими словами.** Старіші тести адаптера чекали голого тексту Answer. Тепер Answer завжди закінчується своїм списком, тож ці тести мають чекати й списку. Ви також додаєте один тест: українське питання отримує український заголовок.

У `tests/test_compatible_chat.py` після `ASK = chat(("user", QUESTION.text))` додайте очікувану відповідь для фікстур. Посилання фікстури — шлях до файлу, тож це код:

```python
# The Answer with the one Citation the fakes confirm: a file path, so code.
ANSWERED_REPLY = (
    f"{ANSWER}\n\n**Sources**\n\n1. Policy 1 \\> Days (` policy-1.md#offset=0-40 `)"
)
```

У `test_openais_client_reads_the_answer_as_a_chat_completion` замініть перевірку content на:

```python
    assert (choice.message.role, choice.message.content) == (
        "assistant",
        ANSWERED_REPLY,
    )
```

Після `test_an_abstention_is_a_completion_with_its_fixed_message` додайте:

```python
async def test_the_sources_are_listed_in_the_language_of_the_question() -> None:
    response = await post(
        app_with(), chat(("user", "Скільки днів щорічної відпустки я отримую?"))
    )

    assert response.status_code == 200
    content = response.json()["choices"][0]["message"]["content"]
    assert content == ANSWERED_REPLY.replace("**Sources**", "**Джерела**")
```

У `tests/test_compatible_chat_stream.py`:

| Де | Зміна |
|---|---|
| Імпорти | Додати `from knowledge_service.compatibility.citations import with_sources`, а `ANSWERED_REPLY,` — у список `from test_compatible_chat import (...)` |
| `chunk_stream` | Додати `language=Language.ENGLISH,` після `include_usage=include_usage,` |
| `test_a_strict_client_rebuilds_the_native_answer` | Див. нижче |
| `test_any_answer_text_is_rebuilt_exactly` | Див. нижче |
| `test_text_that_looks_like_framing_stays_inside_its_chunk` | Див. нижче |
| `test_text_a_native_client_replaces_is_never_sent` | `reply_content(native(blocks), Language.ENGLISH)` і перевірка, що списку немає |
| `test_openais_client_streams_the_answer` | `assert content == ANSWERED_REPLY` |
| `test_the_stream_is_server_sent_events_named_for_the_request` | `assert reply.content == ANSWERED_REPLY` |
| `test_an_answer_withdrawn_after_its_text_streams_only_the_message` | `reply_content(expected, Language.ENGLISH)` |
| `test_a_strict_client_and_a_native_client_rebuild_the_same_answer` | `== reply_content(expected, Language.ENGLISH) == ANSWERED_REPLY` |
| `test_streaming_with_empty_options_streams_without_usage` | `(ANSWERED_REPLY, None)` |

Три заміни з позначкою «див. нижче»:

```python
    assert reply.content == reply_content(native(blocks), Language.ENGLISH)
    assert reply.content.startswith(native(blocks).text + "\n\n**Sources**\n\n1. ")
```

```python
    answer = native(blocks)
    assert answer.text == "".join(deltas)
    assert reply.content == with_sources(
        answer.text, answer.citations, Language.ENGLISH
    )
```

```python
    assert strict_reply(raw).content == reply_content(native(blocks), Language.ENGLISH)
    assert strict_reply(raw).content.startswith(text)
```

А в `test_text_a_native_client_replaces_is_never_sent`:

```python
    assert reply.content == reply_content(native(blocks), Language.ENGLISH)
    assert "**Sources**" not in reply.content
```

Тест Hypothesis використовує `with_sources`, а не `+ sources_section`: випадковий текст може містити рядок із трьох зворотних апострофів, і тоді огорожа спершу закривається.

Перевірка:

```bash
uv run pytest -q -p no:cacheprovider tests/test_compatible_citations.py tests/test_compatible_chat.py tests/test_compatible_chat_stream.py
uv run pyright
```

Очікувано: `154 passed` і 0 помилок.

## Крок 8 — Зламати навмисно

У цьому кроці програмувати не треба.

Цей крок доводить, що тести стережуть найважливіші обіцянки. Робіть по одній зміні, запускайте, записуйте результат і скасовуйте зміну вручну. Не використовуйте `git checkout` на файлі з незакоміченою роботою: він її викидає.

Щоразу запускайте з вимкненим байткодом, щоб Python не взяв старий скомпільований файл:

```bash
PYTHONDONTWRITEBYTECODE=1 uv run pytest -q -p no:cacheprovider tests/test_compatible_citations.py tests/test_compatible_chat.py tests/test_compatible_chat_stream.py
```

| Зміна в `compatibility/citations.py` (або `chat.py`) | На прототипі |
|---|---|
| У `web_link` додати `return source_link` першим рядком | `23 failed, 131 passed` |
| У `_plain` додати `return _single_line(value)` першим рядком | `18 failed, 136 passed` |
| У `web_link` видалити перевірку фрагмента (`if mark and not ...: return None`) | `2 failed, 152 passed` |
| У `_plain` прибрати `_REFERENCES.get(character) or`, залишивши дужки після нього | `4 failed, 150 passed` |
| У `with_sources` повертати `text + sources_section(...)` без `closed_fences` | `4 failed, 150 passed` |
| У `chat.py` змусити `reply_content` повертати `answer.text` для Answer | `8 failed, 146 passed` |

Після скасування кожної зміни: `154 passed`. Hypothesis обирає випадкові входи, тож число може відрізнятися на один-два; але кожна зміна має падати.

Що спростувало б дизайн: клікабельне посилання під Answer, яке не є `source_link` цитування, надісланого нативним стримом цьому читачеві; посилання не на `http` чи `https`; назва, що показується як посилання, зображення, HTML, виділення чи формула; список під утриманням чи збоєм; або список, що відрізняється від нативних цитувань кількістю чи порядком.

## Крок 9 — Оновити архітектуру й модель загроз

У цьому кроці програмувати не треба.

Документи мають казати, як цитування доходять до OpenAI-клієнта.

У `docs/architecture.md` після абзацу про `stream: true` (він закінчується на «`failed` after an error event, else `cancelled`.») додайте порожній рядок і:

```markdown
An Answer's Citations reach an OpenAI client as text, because OpenAI's
chat completion has no field for sources that Open WebUI shows. Under
the Answer, in both forms, the adapter adds a Markdown list: a bold
"Sources" heading ("Джерела" for a Ukrainian Question) and one numbered
line per native `citation` event, in order, naming the Document's
headings, or its title and headings. The line links to the source only
when its link is an `http` or `https` address that `display_url` leaves
unchanged, with at most the anchor's `#offset=` or `#page=` fragment;
any other location, such as a file path, is shown as a code span, and
every ASCII punctuation mark of a title or heading is escaped, so
nothing a Document says becomes a link, an image, or HTML
(`compatibility/citations.py`). A backslash, parenthesis, or square
bracket is written as a character reference, because Open WebUI reads
one after a backslash as math, and a code fence the Answer leaves open
is closed before the list. The list is a view: the native `citation`
events stay the record of what was cited, and an abstention or a
failure has no list.
```

У `docs/threat-model.md`, у таблиці точок входу, в кінці рядка `` `POST /openai/v1/chat/completions` `` замініть «never a value |» на:

```markdown
never a value. An Answer's confirmed Citations follow its text as a Markdown list; only a checked `http` or `https` source link is clickable |
```

Замініть наступний рядок

```markdown
| Citations through the adapter, Open WebUI | Users | M09-T07 to M09-T08 |
```

на:

```markdown
| Open WebUI | Users | M09-T08 |
```

У таблиці Generation перед рядком «A Question floods the model to run up cost» додайте:

```markdown
| A Document's title, heading, or link turns the adapter's list of sources into a link, an image, or HTML in Open WebUI | `compatibility/citations.py` escapes every ASCII punctuation mark of a title or heading, links only an `http` or `https` address that `display_url` leaves unchanged, and shows any other location as a code span; `tests/test_compatible_citations.py::test_only_a_checked_link_is_ever_clickable` parses the list with a CommonMark parser | Rendering in Open WebUI itself (M09-T08) |
```

Перевірка: `make docs-check` завершується з кодом 0.

## Крок 10 — Прогнати перевірки й написати докази

У цьому кроці програмувати не треба.

Додайте нові файли в git, перш ніж запускати хуки: pre-commit дивиться лише на файли, які відстежує git.

```bash
git add -A
uv run ruff format --check .
uv run ruff check .
uv run pyright
make docs-check
make test-unit
make test-integration
git diff --cached --check
uv run pre-commit run
```

На прототипі це дало: 381 files already formatted, all checks passed, 0 помилок, docs-check з кодом 0 і `3905 passed` для юніт-тестів. Інтеграційний набір на прототипі не запускався. Урок не додає інтеграційних тестів і не змінює SQL, тож набір має пройти, як і раніше, з піднятими PostgreSQL, Keycloak і Redis.

Потім своїми словами напишіть `docs/evidence/M09-T07-citations-through-compatibility.md`:

- інваріант, власників і очікуваний збій (блок 1);
- вибраний спосіб показу з прикладом із «Що ви зробите» і чому текст у `content`, а не нове поле;
- правило посилань і правило екранування (блоки 2–4) та дві знахідки рев'ю з їхніми регресійними тестами;
- ваші передбачення з кроку 1 і що сталося насправді;
- повтор і зміну доступу: список будується на кожен запит із підтверджених цитувань цього запиту, тож повторний запит — це нове Question, а цитування, відкликане до кінця відповіді, нативно знімає всю Answer, і списку немає;
- вартість і зовнішні виклики: адаптер не робить власних викликів; рендеринг лінійний щодо щонайбільше `MAX_EVIDENCE` (20) цитувань;
- навмисні поломки з кроку 8 і результати перевірок;
- відомі обмеження і що спростувало б дизайн.

## Чекліст завершення

- [ ] Answer через `/openai/v1/chat/completions`, і одним тілом, і стримом, закінчується списком «Sources» (для українського питання — «Джерела») з одним рядком на кожне нативне цитування, у тому ж порядку.
- [ ] В утримання і збою списку немає.
- [ ] Клікабельне лише посилання `http` чи `https`, яке `display_url` лишає без змін, щонайбільше з `#offset=` чи `#page=`; шлях до файлу, `javascript:`, query чи інший фрагмент показуються як код.
- [ ] Назва чи заголовок із `[`, `!`, `<`, `*`, `www.`, `(` чи `\` показуються точно й нічого не роблять.
- [ ] Огорожа коду, яку Answer лишила відкритою, закривається перед списком.
- [ ] Нативний API і його події `citation` не змінилися; нативний процес використовує `question_language` з тією самою поведінкою.
- [ ] `tests/test_compatible_citations.py` дає `55 passed`; три тестові файли адаптера дають `154 passed`; кожна навмисна поломка з кроку 8 падає, а відновлений код проходить.
- [ ] `docs/architecture.md` і `docs/threat-model.md` оновлено, і кожна перевірка з кроку 10 проходить, хуки теж.
- [ ] Файл доказів написано своїми словами.

## Питання для роздумів

1. Користувач читає Answer в Open WebUI і клікає на перше джерело. Простежте крок за кроком, звідки взялася ця адреса: від сторінки Confluence до кліку. На яких кроках її міг змінити хтось, крім нашого сервера?
2. Нативний стрим надсилає структуровані цитування, а адаптер перетворює їх на текст. Якщо пізніша функція захоче знати, які джерела використала Answer, чому їй варто читати нативні події, а не розбирати текст, який написав адаптер?
3. Локальне джерело має посилання на кшталт `handbook/leave.md#offset=10-200`. Чому ми показуємо їх як код, а не ховаємо, і чому не простим текстом?
4. Перша версія екранувала круглі дужки зворотною скісною рискою, і Open WebUI показав їх як формулу. Що це каже про тестування одним Markdown-парсером, коли справжній клієнт використовує інший? Що б ви перевірили в M09-T08?
5. Читач втрачає доступ до Document між пошуком і кінцем Answer. Що бачить користувач Open WebUI, і який модуль ухвалив це рішення?
6. Який тест упав би першим, якби хтось пізніше «спростив» `web_link`, щоб той приймав будь-яку адресу, що починається з `http`? Який вхід він би використав?
