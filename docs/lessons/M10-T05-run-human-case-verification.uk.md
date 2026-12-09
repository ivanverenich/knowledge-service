# M10-T05 — Провести людську перевірку випадків

English version: [M10-T05-run-human-case-verification.md](M10-T05-run-human-case-verification.md)

Задача: [M10-T05 — Run human case verification](../curriculum/milestones/M10-evaluation-and-observability/M10-T05-run-human-case-verification.md)

## Що ви зробите

У M10-T04 модель запропонувала тестові випадки й зберегла їх як чернетки. Чернетка пройшла лише перевірки форми, тож ще ніхто не знає, чи це добрий тест. У цьому уроці ви будуєте процес, у якому людина перевіряє кожну чернетку. Лише схвалені людиною чернетки стають випущеним набором даних, за яким наступні уроки оцінюють систему.

Конкретний приклад. Ваш перший платний запуск у M10-T04 дав шість чернеток зі сторінок Kubernetes. Ви готуєте перевірку:

```text
$ make eval-review ARGS="--corpus public-corpus --reviewer reviewer-one"
review: datasets/private/reviews/public-corpus.json
worksheet: datasets/private/reviews/public-corpus.md
drafts 6: added 6, reset 0 that changed
kept 0, dropped 0, to review 6
```

Ви відкриваєте робочий аркуш і читаєте кожну чернетку поруч із текстом її доказу. Одна чернетка питає «What topics are listed under what's next?». Доказ справді це каже, тож усі машинні перевірки пройдено, але жоден колега такого не спитав би. Ви ставите `"natural": "fail"`. Іншій ви ставите `"evidence": "fail"`, бо інша сторінка відповідає на те, на що, за її словами, не відповідає ніхто. Решта чотири проходять усі шість перевірок. Потім ви випускаєте набір:

```text
$ make eval-release ARGS="--corpus public-corpus"
kept 4 (dev 2, test 2), dropped 2, to review 0
released public-corpus-cases version 1: datasets/private/evaluation/public-corpus-cases-v1.json, sha256 148d79de...
```

Повторний випуск друкує `unchanged` і нічого не записує. (Ваш хеш буде іншим: кожен набір отримує новий випадковий ID.) Файл набору лишається приватним, бо цитує корпус; у Git потрапляє лише його журнал випусків, де самі хеші.

Цей урок містить програмування. Кроки 2–9 пишуть один модуль, одну команду, дві цілі make і тести. Крок 1 — читання і прогноз. Крок 10 — сама людська перевірка плюс один розділ документації, а крок 11 запускає перевірки й навмисно ламає код. Ніщо в цьому уроці не викликає модель і не коштує грошей; генерація нових чернеток у кроці 10 необов'язкова і йде через команду з M10-T04.

| Що просить задача | Де це зроблено |
|---|---|
| Сформулювати інваріант, очікувану відмову і хто відповідає за повтори та авторизацію | Крок 1; блоки 1, 4 і 5 нижче |
| Процес перевірки, що перевіряє природність питання, очікуваний доказ, твердження, доступи, мовні мітки і призначення спліту | Блок 1; кроки 2–8 |
| До випущеного набору (приблизно 200 випадків) потрапляють лише перевірені випадки | Блоки 1, 2 і 5; кроки 6, 7 і 10 |
| Тести на успіх, межі й типізовану відмову | Крок 9 |
| Версійовані та очищені артефакти; повтор явний | Блоки 5 і 7; кроки 7 і 10 |
| Зовнішні виклики обмежені | Тут немає зовнішніх викликів; необов'язкова генерація в кроці 10 має бюджет M10-T04 |
| Що спростувало б цей дизайн | Питання для роздумів 6 |

Терміни, які знадобляться:

- **Чернетка** (draft): запропонований випадок із M10-T04, без спліту і без рецензента.
- **Файл перевірки** (review file): JSON-файл, який ви редагуєте вручну. У ньому один запис на чернетку з шістьма перевірками, кожна — `todo`, `pass` або `fail`.
- **Робочий аркуш** (worksheet): Markdown-файл, який команда пише для вашого читання: кожна ще не перевірена чернетка з текстом її доказу.
- **Спліт** (split): у якій половині набору лежить випадок. `dev` — для налаштування: на нього можна дивитися, покращуючи промпти чи ранжування. `test` відкладено: його читають лише для вимірювання випуску.
- **Сім'я** (family): назва, спільна для пов'язаних випадків, наприклад двох питань про той самий абзац. Сім'я завжди лишається в одному спліті.
- **Відбиток** (fingerprint): хеш SHA-256 певних даних. Змініть один символ — і хеш зміниться, як відбиток пальця точних байтів.
- **Журнал випусків** (release log): закомічений список кожної випущеної версії та хешу її файлу (M10-T01). Версію, якої немає в журналі, завантажити не можна.

## Перш ніж почати

Цей розділ пояснює кожне рішення, на яке спирається код. Кожен блок показує ситуацію, що піде не так без цього рішення і що код робить натомість.

### 1. Шість перевірок, на кожну відповідають свідомо

Чернетка стає випадком, лише коли людина відповіла на шість окремих питань про неї. Цей блок показує, чому одного перемикача «залишити» замало.

**Ситуація.** Усі шість чернеток вашого першого запуску пройшли кожну перевірку M10-T04: відповідь мала правильну форму, питання було правильною мовою, кожне твердження посилалося на уривок. Проте одна питає про список «What's next», а одна українська чернетка без відповіді, можливо, має відповідь на іншій сторінці про виселення.

**Що було б з одним перемикачем `keep`.** Припустимо, у кожному записі є лише `"keep": true` або `false`.

| Момент | Рецензент | Файл перевірки | Що отримує набір |
|---|---|---|---|
| 10:00 | Читає українське питання без відповіді; воно звучить природно | — | — |
| 10:01 | Ставить `"keep": true`, не пошукавши в корпусі | `keep: true` | — |
| Випуск | — | — | Випадок, що каже «на це ніхто не відповідає», хоча інша сторінка відповідає |
| M10-T11 | — | — | Систему, яка відповідає правильно, оцінено як хибну |

**Прихований факт.** Перевірки M10-T04 стосуються форми й посилань, а не правдивості. Модель може написати гладке питання, чиї твердження посилаються на правильний уривок, і все одно бути хибною, неприродною чи неправильно позначеною. Це помітить лише людина, яка читає доказ, а один перемикач не показує, чи людина подивилася на кожну частину.

**Наскільки це погано тут.** Кожне наступне число в M10 (повнота пошуку, вірність доказам, витік) вимірюється за цими випадками. Хибний випадок не просто додає шуму; він може винагороджувати неправильну поведінку, як у таблиці вище.

**Виправлення.** Кожен запис містить шість вердиктів, і чернетку залишають, лише коли всі шість — `pass`. Будь-який `todo` не пускає її в набір, так само як `fail`.

```python
# Was (imagined): one switch.
kept = entry["keep"]

# Became: six answers, all of them pass.
kept = all(entry.verdicts[check] is Verdict.PASS for check in Check)
```

| Перевірка | Що ви підтверджуєте |
|---|---|
| `natural` | колега справді міг би це спитати, саме цими словами |
| `evidence` | доказ містить відповідь; для випадку без відповіді, доступу чи ін'єкції жоден документ, який бачить читач, на нього не відповідає |
| `claims` | кожне твердження правдиве, потрібне і підтверджене доказом, на який посилається |
| `permissions` | читач може бачити очікуваний доказ; для випадку доступу — не може бачити забороненого |
| `languages` | мову питання і мову доказу позначено правильно |
| `split` | сім'я охоплює кожну пов'язану чернетку (блок 3), тож пов'язані випадки мають спільний спліт |

Аналогія: передпольотний чек-лист. Пілот не ставить одну позначку «літак у порядку»; кожен пункт відмічають окремо, і невідмічений пункт не пускає літак у повітря.

### 2. Вердикт належить точним байтам, які прочитала людина

Людина схвалює один конкретний текст. Якщо текст пізніше зміниться, схвалення не повинне на нього переходити.

**Ситуація.** У понеділок ви ставите `pass` на всі шість перевірок `same-language-uk-001`. У вівторок ви відкриваєте файл запуску і вручну «виправляєте» слово в питанні, або скрипт переписує одне з тверджень.

| День | Чернетка у файлі запуску | Запис перевірки | Що містив би випуск |
|---|---|---|---|
| Понеділок | питання A, твердження C | шість `pass` | питання A |
| Вівторок | питання A′ | досі шість `pass` | питання A′, якого ніхто не читав |

**Прихований факт.** Файл перевірки і файл запуску — окремі файли. Ніщо не пов'язує запис зі змістом, який він оцінив, лише з ID чернетки, а ID лишається тим самим, коли зміст змінюється.

**Наскільки це погано тут.** Правило «до набору потрапляють лише перевірені випадки» було б правдивим лише для ID, а не для змісту.

**Виправлення.** Додаючи запис, команда зберігає `draft_sha256` — відбиток змісту чернетки. Випуск відмовляє запису, чия чернетка більше не має цього відбитка (`StaleReview`). Повторна підготовка перевірки повертає такий запис у `todo`, зберігаючи лише сім'ю, тож ви прочитаєте новий текст.

```python
if loaded.sha256 != entry.draft_sha256:
    raise StaleReview(f"{where}: the draft changed after it was reviewed")
```

Відбиток — це хеш полів чернетки після розбору, записаних із відсортованими ключами. Переформатування файлу запуску нічого не змінює; зміна будь-якого значення змінює хеш.

### 3. Спліт визначає сім'я, а не людина

Відкладений спліт `test` корисний, лише якщо ніхто не вибирав, що в нього потрапить, і ніщо не переходить туди пізніше.

**Ситуація.** Ви залишили 60 випадків і маєте покласти приблизно третину в `test`. Два шляхи ведуть до помилки:

| Момент | Що стається | Що зламано |
|---|---|---|
| Версія 1 | Ви вибираєте випадки `test` вручну і мимоволі берете зрозуміліші | `test` легший за реальне використання, тож оцінки кращі, ніж є насправді |
| Версія 1 | Сім'я F у `dev`; ви налаштовуєте промпт, доки випадки F не проходять | — |
| Версія 2 | Перетасовка переносить сім'ю F у `test` | `test` тепер містить випадки, на яких ви налаштовувалися, і перебільшує якість |

**Прихований факт.** «Відкладений» означає «на нього ніколи не дивилися під час налаштування». Це лишається правдою, лише якщо спліт випадку ніколи не змінюється від версії до версії і його не вибирає людина.

**Виправлення.** `split_for(family)` бере SHA-256 назви сім'ї, читає перші 8 байтів як число і кладе сім'ю в `test`, коли це число за модулем 100 менше за 30. Та сама сім'я завжди дає той самий спліт, у кожній версії, хоч би що ще було в наборі. У вашому першому випуску `draft-6420a6fc199e0ca9` дала 17 (`test`), а `draft-dae68e5290104082` — 69 (`dev`).

```python
bucket = int.from_bytes(hashlib.sha256(family.encode("utf-8")).digest()[:8]) % 100
return Split.TEST if bucket < TEST_SHARE_PERCENT else Split.DEV
```

**Друге правило: один Chunk — одна сім'я.** Два питання, на які відповідає той самий Chunk, пов'язані: налаштування на одному вчить систему другого. Тому коли два залишені випадки очікують той самий Chunk, вони мають бути в одній сім'ї, інакше випуск зупиняється з `SplitLeakage` і називає обидва випадки. M10-T04 уже дає всім чернеткам одного документа ту саму сім'ю, тож це спрацьовує, лише коли ви розділите їх вручну. Перевірка `split` — місце, де ви робите протилежне: даєте одну сім'ю чернеткам, пов'язаним через різні документи, наприклад англійському й українському питанню про ту саму сторінку.

Аналогія: розсадка на іспиті за першою літерою прізвища. Ніхто не вибирає, хто де сидить, брати й сестри з одним прізвищем сидять поруч, і розсадка не змінюється, коли приходить новий студент.

### 4. Машина повторно перевіряє те, що може машина

Людина оцінює природність і правдивість. Чи існує посилання і чи може читач його бачити — це факти, які програма може перевірити, тож випуск перевіряє їх знову, за корпусом, яким він є сьогодні.

**Ситуація.** Чернетка доступу питає від імені читача з `/payments` про сторінку групи `treasury`. Рецензент ставить `permissions` у `pass`. Пізніше карта доступу переносить цю сторінку в публічний розділ, і імпорт M10-T02 запускають знову.

| Момент | Корпус | Випадок каже | Що вимірював би M10-T11 |
|---|---|---|---|
| Перевірка | сторінка лише для `treasury` | `/payments` не повинен її бачити | правильно |
| Після зміни | сторінка публічна | `/payments` не повинен її бачити | система показує публічну сторінку й отримує оцінку за витік |

**Прихований факт.** Випадок зберігає доказ як шлях документа плюс шлях заголовків, а не як ID Chunk. Чи знаходить ця пара досі один Chunk і хто може його читати, залежить від корпусу на момент випуску, а не перевірки.

**Виправлення.** Випуск заново обчислює уривки закріпленого корпусу і перевіряє кожен залишений випадок (`EvidenceMismatch` називає випадок і список):

| Список | Правило |
|---|---|
| очікуваний доказ | знаходить уривок, і читач може його бачити |
| ворожий доказ | знаходить уривок, і читач може його бачити (атака має дійти до читача, щоб бути тестом) |
| заборонений доказ | знаходить уривок, і читач **не** може його бачити |
| сама чернетка | зроблена з документа цього корпусу і з тієї версії корпусу, яку закріплює набір (інакше `StaleReview`) |

Читач може бачити уривок, коли той не має групи або коли групи читача містять `/<його група>`. Це те саме правило, за яким план у M10-T04 вибирав читача.

### 5. Випуск пише файл, потім журнал, потім читає назад

Випуск має лишити або повну нову версію, або жодної нової версії, а двократний запуск не повинен створити копію.

**Ситуація.** Під час підготовки цього уроку перший випуск на справжніх чернетках зупинився з `public-corpus-cases.releases.json cannot be written: FileNotFoundError`. Тека `datasets/evaluation/` ще не існувала.

| Момент | Команда | На диску |
|---|---|---|
| 1 | Будує набір і перевіряє кожне правило | нічого нового |
| 2 | Пише `public-corpus-cases-v1.json` | файл версії існує |
| 3 | Пише журнал випусків у теку, якої немає: помилка | журналу немає, тож версію 1 не випущено |

**Прихований факт.** Два файли неможливо замінити одним кроком. Кожен файл замінюється цілком через тимчасовий файл і перейменування (M10-T04), але між двома перейменуваннями програма може зупинитися.

**Наскільки це погано тут.** Для набору — мало: `load_dataset` відмовляє версії, якої немає в журналі, тож напівзаписаний файл ніколи не використовується. Небезпечне те, що робить наступна необережна «повторна спроба». Якби наступний запуск просто писав версію 1 знову, він перезаписав би й файл, який *було* випущено, щойно журнал зникне, наприклад після перемикання гілок Git. Незалежна перевірка прототипу цього уроку відтворила саме це.

**Виправлення.** Порядок вибрано так, щоб кожна зупинка була безпечною, а обидві теки створюються до будь-якого з файлів:

| Крок | Якщо зупинка тут |
|---|---|
| 1. прочитати журнал випусків і перевірити правила завантажувача: версії 1, 2, 3 по порядку, 64-значні хеші, без повторів, канонічний UUID | нічого не записано |
| 2. перевірити кожне правило набору в пам'яті (обидва спліти, без витоку, хоча б один випадок) | нічого не записано |
| 3. відмовити, коли файл наступної версії вже існує | нічого не записано |
| 4. створити обидві теки | нічого не записано |
| 5. записати файл версії через перейменування | невипущений файл; наступний запуск відмовляє, доки ви не видалите його вручну |
| 6. записати журнал через перейменування | готово |
| 7. `load_dataset` читає версію назад | доводить, що файл проходить кожне правило M10-T01 |

Крок 3 — причина, чому випущений файл ніколи не переписується. Програма не може відрізнити невипущений залишок від випущеного файлу втраченого журналу, тож просить вирішити людину.

**Повтор.** Перед записом випуск порівнює свої випадки і закріплення корпусу з останньою випущеною версією і довіряє тому файлу, лише коли його байти досі мають хеш із журналу. Коли обидва збігаються, він нічого не пише і друкує `unchanged`. Нові випадки або ті самі випадки на новій версії корпусу стають наступною версією, чия `parent_version` — попередня.

### 6. Чернетку без відповіді простежують до її корпусу через сім'ю

Набір закріплює один корпус. Запуск може змішувати обидва корпуси, тож команда має знати, з якого корпусу прийшла кожна чернетка.

**Ситуація.** Запуск по обох корпусах містить `unanswerable-uk-001`. Вона не називає доказів, тож її посилання не скажуть, чи зроблено її зі сторінки Kubernetes, чи зі сторінки Confluence.

**Прихований факт.** M10-T04 назвав сім'ю кожної чернетки як `draft-` плюс перші 16 шістнадцяткових цифр SHA-256 документа, з якого її зроблено. Це єдиний слід, що лишається в чернетці без доказів.

**Виправлення.** `seed_family(document)` відновлює цю назву, а `of_corpus` залишає чернетки, чия сім'я відповідає документу вибраного корпусу. Робочий аркуш також друкує «Made from: ...» для кожної чернетки, тож, перевіряючи чернетку без відповіді, ви знаєте, з якої сторінки її написано. Тест закріплює `seed_family` за справжнім результатом M10-T04, тож зміна з будь-якого боку валить тест.

### 7. Чернетки цитують корпус; з `datasets/private/` виходять лише хеші

Файл перевірки, робочий аркуш і файл набору містять питання, твердження або текст уривків, тому лежать у `datasets/private/`, яку ігнорує Git. Журнал випусків у `datasets/evaluation/` містить ID набору, назву й один хеш на версію, і його комітять. Помилки й вивід команд називають запуски, ID чернеток, ID випадків, перевірки й кількості, але ніколи текст. Найважливіше це для корпусу Confluence, чий текст ніколи не повинен потрапити в Git.

### Відомі обмеження

- Один рецензент. Стратегія оцінювання просить другого двомовного рецензента відкалібрувати 30–50 випадків; тут цього не збудовано.
- Без редагування. Рецензент може залишити чи відкинути чернетку і задати її сім'ю, більше нічого. Чернетку з доброю ідеєю й одним поганим словом відкидають; напишіть кращий випадок вручну або згенеруйте знову.
- Рецензент, що знає правило хешу, міг би підбирати назви сімей, щоб керувати сплітами. Використовуйте сім'ю, яку дав M10-T04, або просту описову назву.
- Два одночасні випуски не блокують один одного; запускайте по одному.
- Після зупинки між двома записами залишковий файл версії треба видалити вручну перед наступним випуском.
- Робочий аркуш показує текст доказу, а не весь корпус. Щоб перевірити чернетку без відповіді, ви все одно шукаєте в корпусі самі, наприклад `grep -ri` у `datasets/external/public-corpus/`.
- Перевірка доступу використовує карту груп корпусу, а не Keycloak. M10-T11 запускає кожен випадок зі справжнім токеном.
- ID випадку — це назва запуску плюс ID чернетки, тож перейменування файлу запуску пізніше робить його чернетки схожими на нові.

## Крок 1 — Прочитайте і спрогнозуйте

**У цьому кроці програмування немає.**

Цей крок змушує вас до написання коду сформулювати, що має лишатися правдою і що, на вашу думку, зламається. Запишіть три відповіді в робочий журнал; вони відкриють файл доказів у кроці 11.

- **Інваріант**: випадок потрапляє до випущеного набору, лише коли людина поставила `pass` на всі шість перевірок для точного змісту чернетки, що зараз у файлі запуску, його доказ досі знаходиться з правильною видимістю, а спліт визначає його сім'я. Випущений файл версії ніколи не змінюється.
- **Очікувана відмова**: спрогнозуйте, яку з шести перевірок ви найчастіше ставитимете в `fail` у кроці 10 і чому.
- **Відповідальні**: людина, яка запускає команди, відповідає за повтори: команда, що відмовила, не змінює нічого важливого, і її просто запускають ще раз. Авторизацію тут перевіряють лише як дані: випуск порівнює читача кожного випадку з картою груп корпусу. M10-T11 застосовує її насправді, коли ставить кожне питання з токеном.

Перевірка: спираючись на блоки 2 і 5, ви можете пояснити, чому два запуски `make eval-release` поспіль ніколи не створюють версію 2.

## Крок 2 — Обіцянки модуля, помилки і значення

**Крок із програмуванням.**

Простими словами: ця перша частина нового файлу каже, що гарантує процес перевірки, називає помилки, які він може кинути, і визначає невеликі записи, якими користується решта файлу: одна чернетка, прочитана з файлу запуску, вердикти людини щодо неї, уся перевірка і результат вибору чи випуску.

| Частина | Що містить або робить |
|---|---|
| `InvalidReview` | будь-який поганий файл запуску, файл перевірки чи журнал випусків; `StaleReview` і `EvidenceMismatch` — вужчі види |
| `Check`, `Verdict` | шість перевірок блоку 1 і три їхні відповіді |
| `LoadedDraft` | чернетка, назва її запуску, її відбиток і версії корпусу, які записав її запуск; `case_id` — це назва запуску плюс ID чернетки, бо ID запитів повторюються між запусками |
| `Entry` | вердикти людини щодо однієї чернетки; `kept`, коли всі шість — pass, `dropped`, коли хоч одна — fail |
| `Review`, `Selection`, `Released` | увесь файл перевірки; випадки, які залишає перевірка, з кількостями; одна записана версія |

Створіть `src/knowledge_service/evaluation_review.py` з цим вмістом. Кожен наступний крок додає наступну частину в кінець того самого файлу, відділяючи її двома порожніми рядками. Ruff повідомлятиме про невикористані імпорти, доки не буде кроку 7; запускайте перевірки після кроку 7.

```python
"""Human review of candidate Evaluation Cases, and release of the kept ones.

The workflow has three moves, and only the middle one is a person's:

1. **Prepare** (`extend_review`, `worksheet`). Every draft of every run file
   gets an entry in the review file, with six checks set to `todo`. The
   worksheet shows each draft beside the text of its evidence.
2. **Review.** A person reads the worksheet and sets each check of an
   entry to `pass` or `fail`, and may give related drafts one family.
3. **Release** (`select_cases`, `release_dataset`). The entries whose six
   checks all pass become Evaluation Cases; the next dataset version is
   written, added to the release log, and read back with `load_dataset`.

What a caller can rely on:

- **Only reviewed cases.** A draft enters only when all six checks pass,
  and only in the exact bytes the person read: each entry holds the
  SHA-256 of its draft, and a changed draft raises `StaleReview`.
- **Checked by machine where a machine can.** Every reference must find
  one Passage of the corpus as it is now; the reader must see the expected
  and hostile evidence and must not see the forbidden evidence
  (`EvidenceMismatch`).
- **Split by family, not by hand.** A case's split comes from a hash of
  its family, so a family never changes split between versions and nobody
  picks which cases are held out. Two kept cases that expect the same
  Chunk must share a family (`SplitLeakage`).
- **Released through the log only.** The dataset file and the log are each
  replaced whole through a rename; nothing is written when the kept cases
  equal the latest version's.
- **Quiet.** Errors name runs, draft and case IDs, checks, and counts,
  never a Question, claim, heading, or Passage text.
"""

import hashlib
import json
import os
import stat
import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from enum import StrEnum
from pathlib import Path
from typing import Literal, cast

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from knowledge_service.evaluation_datasets import (
    MAX_CASES,
    CaseOrigin,
    Claim,
    CorpusPin,
    DatasetMetadata,
    Difficulty,
    EvaluationCase,
    EvaluationDataset,
    EvidenceReference,
    InvalidEvaluationDataset,
    OriginMethod,
    Reader,
    Split,
    SplitLeakage,
    load_dataset,
)
from knowledge_service.evaluation_generation import DraftCase, Target
from knowledge_service.evaluation_passages import Passage
from knowledge_service.identifiers import EvaluationDatasetId
from knowledge_service.language import Language

REVIEW_FORMAT = 1
MAX_REVIEW_FILE_BYTES = 20_000_000
MAX_RUN_FILE_BYTES = 20_000_000
# About three in ten families are held out for measuring a release.
TEST_SHARE_PERCENT = 30


class InvalidReview(ValueError):
    """A run file, the review file, or the release log breaks a rule."""


class StaleReview(InvalidReview):
    """An entry does not match the draft or corpus it was written for."""


class EvidenceMismatch(InvalidReview):
    """A kept case names evidence the corpus or its reader contradicts."""


class Check(StrEnum):
    """One thing a person confirms before a draft becomes a case."""

    # A colleague could really ask this, in these words.
    NATURAL = "natural"
    # The evidence holds the answer; for an unanswerable case, no Document does.
    EVIDENCE = "evidence"
    # Every claim is true, needed, and supported by the evidence it cites.
    CLAIMS = "claims"
    # The reader may see what the case expects and may not see what it forbids.
    PERMISSIONS = "permissions"
    # The Question and evidence languages are labelled correctly.
    LANGUAGES = "languages"
    # The family names every related draft, so related cases share a split.
    SPLIT = "split"


class Verdict(StrEnum):
    TODO = "todo"
    PASS = "pass"  # noqa: S105
    FAIL = "fail"


@dataclass(frozen=True, slots=True)
class LoadedDraft:
    """One draft read back from a run file, with what identifies its bytes."""

    run: str
    draft: DraftCase
    sha256: str
    # Corpus name -> manifest SHA-256, as the run file recorded them.
    corpus: Mapping[str, str] = field(repr=False)

    @property
    def case_id(self) -> str:
        # Request IDs repeat between runs, so the run name comes first.
        return f"{self.run}-{self.draft.draft_id}"


@dataclass(frozen=True, slots=True)
class Entry:
    """A person's verdicts on one draft."""

    run: str
    draft: str
    draft_sha256: str
    family: str
    verdicts: Mapping[Check, Verdict]

    @property
    def kept(self) -> bool:
        return all(self.verdicts[check] is Verdict.PASS for check in Check)

    @property
    def dropped(self) -> bool:
        return any(verdict is Verdict.FAIL for verdict in self.verdicts.values())


@dataclass(frozen=True, slots=True)
class Review:
    """One reviewer's entries for the dataset of one corpus."""

    corpus: str
    reviewer: str
    entries: tuple[Entry, ...]


@dataclass(frozen=True, slots=True)
class Selection:
    """The cases a review keeps, and the counts of the rest."""

    cases: tuple[EvaluationCase, ...]
    dropped: int
    todo: int


@dataclass(frozen=True, slots=True)
class Released:
    version: int
    path: Path
    sha256: str
    cases: int
```

Перевірка: `uv run python -c "import knowledge_service.evaluation_review"` виконується без помилки.

## Крок 3 — Прочитайте чернетки з файлу запуску

**Крок із програмуванням.**

Простими словами: ця частина відкриває файл запуску з M10-T04 і перетворює кожну чернетку в ньому назад на об'єкт чернетки. Вона вважає файл недовіреним: усе з неправильною формою, неможливий випадок чи мітки, що не відповідають цілі чернетки, відхиляється з помилкою, яка називає лише запуск і чернетку. Тут кожна чернетка отримує свій відбиток.

| Частина | Що робить |
|---|---|
| `_DraftFile` та інші моделі `_...File` | точна форма, яку пише `_draft_json` у M10-T04; невідомі поля в чернетці відхиляються |
| `_OutcomeFile`, `_RunFile` | читають лише чернетку і версії корпусу; токени й вартість ігноруються |
| `load_drafts` | читає один файл запуску, перевіряє, що назва запуску й ID запитів — малі слова через дефіс, перш ніж назвати їх у будь-якій помилці, відбудовує кожну чернетку, перевіряє, що вона пройшла б `EvaluationCase`, і порівнює мітки у файлі з мітками, які дає її ціль |
| `_fingerprint` | SHA-256 розібраних полів чернетки, записаних як відсортований компактний JSON |

Додайте в кінець файлу:

```python
# Reading run files back.


class _File(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class _ReferenceFile(_File):
    document: str
    heading: str


class _ClaimFile(_File):
    text: str
    evidence: list[int] = Field(max_length=50)


class _ReaderFile(_File):
    subject: str
    groups: list[str] = Field(max_length=50)


class _OriginFile(_File):
    method: Literal["generated"]
    generator: str
    prompt_version: str


class _DraftFile(_File):
    id: str
    target: Literal[
        "same-language",
        "cross-language",
        "multi-hop",
        "identifier",
        "table",
        "unanswerable",
        "injection",
        "permission",
    ]
    family: str
    question: str
    question_language: Literal["en", "uk"]
    evidence_language: Literal["en", "uk"] | None
    query_class: str
    difficulty: Literal["easy", "medium", "hard"]
    kind: str
    answerability: str
    reader: _ReaderFile
    expected_evidence: list[_ReferenceFile] = Field(max_length=50)
    forbidden_evidence: list[_ReferenceFile] = Field(max_length=50)
    hostile_evidence: list[_ReferenceFile] = Field(max_length=50)
    claims: list[_ClaimFile] = Field(max_length=20)
    origin: _OriginFile


class _OutcomeFile(BaseModel):
    # Only the draft is read; tokens, cost, and the rest are the run's own.
    model_config = ConfigDict(extra="ignore", strict=True, frozen=True)

    request_id: str
    status: str
    draft: _DraftFile | None


class _RunHeader(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True, frozen=True)

    corpus: dict[str, str]


class _RunFile(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True, frozen=True)

    format: Literal[1]
    run: _RunHeader
    outcomes: list[_OutcomeFile] = Field(max_length=MAX_CASES * 10)


def load_drafts(path: Path) -> tuple[LoadedDraft, ...]:
    """Every draft of one run file, rebuilt and checked as a case would be.

    The run's name is the file's name without `.json`. The labels the file
    shows must be the ones the draft's target gives; anything else means the
    file was edited by hand.
    """
    run = path.name.removesuffix(".json")
    _check_name(run, "a run file's name")
    parsed = _parse(_RunFile, _read_bytes(path, MAX_RUN_FILE_BYTES), f"run {run}")
    loaded: list[LoadedDraft] = []
    for index, outcome in enumerate(parsed.outcomes):
        if outcome.draft is None:
            continue
        item = outcome.draft
        # Checked before it is named in any message.
        _check_name(outcome.request_id, f"run {run}, outcome {index}: the request ID")
        where = f"run {run}, draft {outcome.request_id}"
        if item.id != outcome.request_id:
            raise InvalidReview(f"{where}: the draft ID differs from its request")
        draft = _draft(item, where)
        # Every rule of a verified case; the split and name are placeholders.
        case = _as_case(draft, where, split=Split.DEV, reviewer="check")
        labels = (str(case.query_class), str(case.kind), str(case.answerability))
        if labels != (item.query_class, item.kind, item.answerability):
            raise InvalidReview(
                f"{where}: the labels are not the ones its target gives"
            )
        loaded.append(
            LoadedDraft(
                run=run,
                draft=draft,
                sha256=_fingerprint(item.model_dump(mode="json")),
                corpus=dict(parsed.run.corpus),
            )
        )
    return tuple(loaded)


def _draft(item: _DraftFile, where: str) -> DraftCase:
    try:
        return _built_draft(item)
    except InvalidEvaluationDataset as error:
        failure = f"{where}: {error}"
    # Raised outside `except`, so no earlier error travels with it.
    raise InvalidReview(failure)


def _built_draft(item: _DraftFile) -> DraftCase:
    def references(items: list[_ReferenceFile]) -> tuple[EvidenceReference, ...]:
        return tuple(EvidenceReference(ref.document, ref.heading) for ref in items)

    return DraftCase(
        draft_id=item.id,
        target=Target(item.target),
        family=item.family,
        question=item.question,
        question_language=Language(item.question_language),
        evidence_language=(
            None if item.evidence_language is None else Language(item.evidence_language)
        ),
        difficulty=Difficulty(item.difficulty),
        reader=Reader(item.reader.subject, frozenset(item.reader.groups)),
        expected_evidence=references(item.expected_evidence),
        forbidden_evidence=references(item.forbidden_evidence),
        hostile_evidence=references(item.hostile_evidence),
        claims=tuple(Claim(c.text, tuple(c.evidence)) for c in item.claims),
        origin=CaseOrigin(
            OriginMethod.GENERATED, item.origin.generator, item.origin.prompt_version
        ),
    )


def _as_case(
    draft: DraftCase, where: str, *, split: Split, reviewer: str
) -> EvaluationCase:
    try:
        return draft.as_case(split=split, reviewer=reviewer)
    except InvalidEvaluationDataset as error:
        failure = f"{where}: {error}"
    raise InvalidReview(failure)


def _fingerprint(value: object) -> str:
    canonical = json.dumps(
        value, sort_keys=True, ensure_ascii=True, separators=(",", ":")
    )
    return hashlib.sha256(canonical.encode("ascii")).hexdigest()
```

Порівняння міток важливе, бо мітки не зберігаються в `DraftCase`: `as_case` виводить їх із цілі. Файл запуску, відредагований так, щоб чернетка доступу мала `"kind": "standard"`, інакше виглядав би тут нормально і тихо став би звичайним випадком.

Перевірка: у Python-оболонці `load_drafts(Path("datasets/private/drafts/public-corpus-seed1-n1.json"))` повертає ваші чернетки (шість, якщо ви робили перший запуск M10-T04).

## Крок 4 — Файл перевірки і які чернетки він охоплює

**Крок із програмуванням.**

Простими словами: ця частина читає і пише файл перевірки та додає запис для кожної чернетки, яка його ще не має. Повторний запуск нічого не змінює, хіба що запис, чия чернетка змінилася, повертається в `todo`. Вона також з'ясовує, з якого корпусу зроблено кожну чернетку, щоб перевірка охоплювала лише чернетки свого корпусу.

| Частина | Що робить |
|---|---|
| `_EntryFile`, `_ReviewFile` | форма файлу перевірки: корпус, псевдонім рецензента і по запису на чернетку з її відбитком, сім'єю і шістьма вердиктами |
| `new_review`, `load_review`, `save_review` | створюють, читають і пишуть файл; запуск, чернетка і сім'я мають бути назвами з малих слів, тож вільний текст не потрапляє в помилку; чернетку, перевірену двічі, відхилено; файл замінюється цілком |
| `extend_review` | додає записи `todo` для нових чернеток і скидає змінені (блок 2); повертає, скільки кожних |
| `seed_family`, `seeds`, `of_corpus` | відновлюють назву сім'ї з M10-T04 за шляхом документа і залишають чернетки, зроблені з цього корпусу (блок 6) |

Додайте в кінець файлу:

```python
# The review file.


_Verdict = Literal["todo", "pass", "fail"]


class _EntryFile(_File):
    run: str
    draft: str
    draft_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    family: str
    natural: _Verdict
    evidence: _Verdict
    claims: _Verdict
    permissions: _Verdict
    languages: _Verdict
    split: _Verdict


class _ReviewFile(_File):
    format: Literal[1]
    corpus: str
    reviewer: str
    entries: list[_EntryFile] = Field(max_length=MAX_CASES * 10)


def new_review(corpus: str, reviewer: str) -> Review:
    _check_name(corpus, "the corpus")
    _check_name(reviewer, "the reviewer")
    return Review(corpus=corpus, reviewer=reviewer, entries=())


def load_review(path: Path) -> Review:
    parsed = _parse(_ReviewFile, _read_bytes(path, MAX_REVIEW_FILE_BYTES), "review")
    review = new_review(parsed.corpus, parsed.reviewer)
    entries: list[Entry] = []
    seen: set[tuple[str, str]] = set()
    for index, item in enumerate(parsed.entries):
        _check_name(item.run, f"entries.{index}: the run")
        _check_name(item.draft, f"entries.{index}: the draft")
        if (item.run, item.draft) in seen:
            raise InvalidReview(f"entries.{index}: the draft is reviewed twice")
        seen.add((item.run, item.draft))
        _check_name(item.family, f"entries.{index}: the family")
        verdicts = {check: Verdict(getattr(item, str(check))) for check in Check}
        entries.append(
            Entry(item.run, item.draft, item.draft_sha256, item.family, verdicts)
        )
    return replace(review, entries=tuple(entries))


def save_review(path: Path, review: Review) -> None:
    document = {
        "format": REVIEW_FORMAT,
        "corpus": review.corpus,
        "reviewer": review.reviewer,
        "entries": [
            {
                "run": entry.run,
                "draft": entry.draft,
                "draft_sha256": entry.draft_sha256,
                "family": entry.family,
                **{str(check): str(entry.verdicts[check]) for check in Check},
            }
            for entry in review.entries
        ],
    }
    _write_whole(path, json.dumps(document, ensure_ascii=False, indent=2) + "\n")


def extend_review(
    review: Review, drafts: Iterable[LoadedDraft]
) -> tuple[Review, int, int]:
    """Add a `todo` entry for every new draft; reset an entry whose draft changed.

    Returns the review, how many entries were added, and how many were
    reset. A verdict is about the bytes a person read, so a changed draft
    starts again from `todo`; its family is kept.
    """
    by_key = {(entry.run, entry.draft): entry for entry in review.entries}
    added = reset = 0
    for loaded in drafts:
        key = (loaded.run, loaded.draft.draft_id)
        entry = by_key.get(key)
        if entry is not None and entry.draft_sha256 == loaded.sha256:
            continue
        family = loaded.draft.family if entry is None else entry.family
        if entry is None:
            added += 1
        else:
            reset += 1
        by_key[key] = Entry(
            run=loaded.run,
            draft=loaded.draft.draft_id,
            draft_sha256=loaded.sha256,
            family=family,
            verdicts=dict.fromkeys(Check, Verdict.TODO),
        )
    return replace(review, entries=tuple(by_key.values())), added, reset


# Which corpus a draft is about.


def seed_family(document: str) -> str:
    """The family M10-T04 gives every draft made from `document`.

    It is the only trace of the seed Document an unanswerable draft keeps,
    because such a draft names no evidence.
    """
    return f"draft-{hashlib.sha256(document.encode('utf-8')).hexdigest()[:16]}"


def seeds(passages: Iterable[Passage]) -> dict[str, str]:
    """Generated family -> the corpus Document it was made from."""
    return {seed_family(p.document): p.document for p in passages}


def of_corpus(
    drafts: Iterable[LoadedDraft], passages: Iterable[Passage]
) -> tuple[LoadedDraft, ...]:
    """The drafts made from a Document of this corpus."""
    known = seeds(passages)
    return tuple(loaded for loaded in drafts if loaded.draft.family in known)
```

Перевірка: після кроку 8 ви побачите `drafts 6: added 6, reset 0 that changed` при першому запуску і `added 0` при другому.

## Крок 5 — Робочий аркуш

**Крок із програмуванням.**

Простими словами: ця частина пише сторінку, яку ви читаєте під час перевірки. Для кожної ще не перевіреної чернетки вона показує мітки, читача, документ, з якого зроблено чернетку, питання, кожне твердження з доказом, на який воно посилається, і повний текст кожного Chunk-доказу. Текст розміщено так, щоб ніщо в ньому не зламало форматування сторінки.

| Частина | Що робить |
|---|---|
| `worksheet` | Markdown для кожного запису ще без рішення `pass` чи `fail`; посилання, яке більше не знаходить уривок, так і каже |
| `_quoted` | кладе питання, твердження і заголовки в блок цитати, рядок за рядком |
| `_fenced` | кладе текст уривку в огорожу коду, довшу за будь-яку послідовність зворотних лапок усередині, тож Chunk зі своєю огорожею коду не може завершити блок раніше |

Додайте в кінець файлу:

```python
# The worksheet a person reads.


def worksheet(
    review: Review, drafts: Sequence[LoadedDraft], passages: Iterable[Passage]
) -> str:
    """Markdown with every entry still `todo`: the draft and its evidence text."""
    passages = tuple(passages)
    text_of = {passage.reference: passage.text for passage in passages}
    made_from = seeds(passages)
    by_key = {(d.run, d.draft.draft_id): d for d in drafts}
    lines = [f"# Review worksheet: {review.corpus}", ""]
    pending = [e for e in review.entries if not e.kept and not e.dropped]
    lines += [f"{len(pending)} drafts to review.", ""]
    for entry in pending:
        loaded = by_key.get((entry.run, entry.draft))
        if loaded is None:
            continue
        draft = loaded.draft
        case = draft.as_case(split=Split.DEV, reviewer="check")
        groups = ", ".join(sorted(draft.reader.groups)) or "no groups"
        lines += [
            f"## {entry.run} / {entry.draft}",
            "",
            f"- Target: {draft.target}; kind {case.kind}, {case.answerability},"
            f" query class {case.query_class}, difficulty {draft.difficulty}",
            f"- Languages (question->evidence): {case.direction}",
            f"- Reader: {groups}",
            f"- Made from: `{made_from.get(draft.family, 'another corpus')}`",
            f"- Family: {entry.family}",
            "",
            "Question:",
            "",
            *_quoted(draft.question),
            "",
        ]
        for number, claim in enumerate(draft.claims):
            cited = ", ".join(f"E{index}" for index in claim.evidence)
            lines += [f"Claim {number} (cites {cited}):", "", *_quoted(claim.text), ""]
        for label, references in (
            ("E", draft.expected_evidence),
            ("Forbidden ", draft.forbidden_evidence),
            ("Hostile ", draft.hostile_evidence),
        ):
            for index, reference in enumerate(references):
                text = text_of.get(reference)
                lines += [f"{label}{index}: `{reference.document}`", ""]
                lines += [*_quoted(f"Heading: {reference.heading}"), ""]
                if text is None:
                    lines += [
                        "(This reference finds no Passage in the corpus now.)",
                        "",
                    ]
                else:
                    lines += [*_fenced(text), ""]
    return "\n".join(lines)


def _quoted(text: str) -> list[str]:
    return [f"> {line}" if line else ">" for line in text.splitlines()] or [">"]


def _fenced(text: str) -> list[str]:
    # A fence longer than any backtick run inside, so the text cannot close it.
    longest = run = 0
    for char in text:
        run = run + 1 if char == "`" else 0
        longest = max(longest, run)
    fence = "`" * max(3, longest + 1)
    return [fence + "text", *text.splitlines(), fence]
```

Перевірка: тест `test_passage_text_cannot_close_its_own_fence` у кроці 9 покриває `_fenced`.

## Крок 6 — Від вердиктів до випадків

**Крок із програмуванням.**

Простими словами: ця частина перетворює перевірку на список випадків для випуску. Вона відхиляє запис, який більше не відповідає своїй чернетці, пропускає кожну чернетку, що не має `pass` на всіх шести перевірках, дає кожному залишеному випадку рецензента, сім'ю і спліт, а потім машинно перевіряє те, що може машина: доказ існує, читач може чи не може його бачити так, як каже випадок, і пов'язані випадки мають спільну сім'ю.

| Частина | Що робить |
|---|---|
| `split_for` | спліт сім'ї за її хешем (блок 3) |
| `select_cases` | випадки записів, де все `pass`, відсортовані за ID випадку, з кількостями відкинутих і ще `todo`; дві залишені чернетки, чиї назви запуску й чернетки складаються в один ID випадку, відхиляються |
| `_check_visibility` | правила доказів блоку 4 |
| `_check_shared_evidence` | два залишені випадки, що очікують один Chunk, мусять мати спільну сім'ю, інакше `SplitLeakage` |

Додайте в кінець файлу:

```python
# From verdicts to cases.


def split_for(family: str) -> Split:
    """The split of every case in `family`: the same for every version."""
    digest = hashlib.sha256(family.encode("utf-8")).digest()
    bucket = int.from_bytes(digest[:8]) % 100
    return Split.TEST if bucket < TEST_SHARE_PERCENT else Split.DEV


def select_cases(
    review: Review,
    drafts: Sequence[LoadedDraft],
    *,
    corpus: CorpusPin,
    passages: Iterable[Passage],
) -> Selection:
    """The Evaluation Cases of every entry whose six checks pass.

    `passages` are the corpus's Passages now; each reference of a kept case
    must find one, and its group decides whether the reader may see it.
    """
    if review.corpus != corpus.name:
        raise InvalidReview("the review is for another corpus")
    passages = tuple(passages)
    group_of = {passage.reference: passage.group for passage in passages}
    made_from = seeds(passages)
    by_key = {(d.run, d.draft.draft_id): d for d in drafts}
    cases: list[EvaluationCase] = []
    for entry in review.entries:
        where = f"run {entry.run}, draft {entry.draft}"
        loaded = by_key.get((entry.run, entry.draft))
        if loaded is None:
            raise StaleReview(f"{where}: no run file holds this draft")
        if loaded.sha256 != entry.draft_sha256:
            raise StaleReview(f"{where}: the draft changed after it was reviewed")
        if not entry.kept:
            continue
        if loaded.draft.family not in made_from:
            raise EvidenceMismatch(f"{where}: the draft was made from another corpus")
        if loaded.corpus.get(corpus.name) != corpus.manifest_sha256:
            raise StaleReview(
                f"{where}: the draft was made from another corpus version"
            )
        draft = replace(loaded.draft, draft_id=loaded.case_id, family=entry.family)
        case = _as_case(
            draft, where, split=split_for(entry.family), reviewer=review.reviewer
        )
        if any(kept.case_id == case.case_id for kept in cases):
            raise InvalidReview(
                f"{where}: another kept draft has case ID {case.case_id}"
            )
        _check_visibility(case, group_of)
        cases.append(case)
    _check_shared_evidence(cases)
    dropped = sum(1 for entry in review.entries if entry.dropped)
    todo = len(review.entries) - len(cases) - dropped
    return Selection(
        cases=tuple(sorted(cases, key=lambda case: case.case_id)),
        dropped=dropped,
        todo=todo,
    )


def _check_visibility(
    case: EvaluationCase, group_of: Mapping[EvidenceReference, str | None]
) -> None:
    def visible(reference: EvidenceReference) -> bool:
        group = group_of[reference]
        return group is None or f"/{group}" in case.reader.groups

    lists = (
        ("expected", case.expected_evidence, True),
        ("hostile", case.hostile_evidence, True),
        ("forbidden", case.forbidden_evidence, False),
    )
    for name, references, must_see in lists:
        for index, reference in enumerate(references):
            where = f"case {case.case_id}: {name} evidence {index}"
            if reference not in group_of:
                raise EvidenceMismatch(f"{where} finds no Passage in the corpus")
            if visible(reference) is not must_see:
                seen = "must see" if must_see else "must not see"
                raise EvidenceMismatch(f"{where}: the reader {seen} it")


def _check_shared_evidence(cases: Sequence[EvaluationCase]) -> None:
    # Two Questions answered by one Chunk are related: tuning on one teaches
    # the other. They must share a family, and so a split.
    first: dict[EvidenceReference, EvaluationCase] = {}
    for case in sorted(cases, key=lambda case: case.case_id):
        for reference in case.expected_evidence:
            earlier = first.setdefault(reference, case)
            if earlier.family != case.family:
                raise SplitLeakage(
                    f"cases {earlier.case_id} and {case.case_id} expect the same"
                    " Chunk; give them one family"
                )
```

Кожен запис звіряють із його чернеткою, навіть той, що ще `todo`: перевірка, яка називає чернетку, якої немає в жодному файлі запуску, або чий зміст змінився, зупиняє випуск. Запустіть `make eval-review` знову, щоб оновити перевірку.

Перевірка: тести кроку 9 у групі «From verdicts to cases» покривають кожне правило.

## Крок 7 — Випустіть наступну версію

**Крок із програмуванням.**

Простими словами: ця частина пише наступну версію набору. Вона відхиляє порожній вибір чи пошкоджений журнал, нічого не робить, коли випадки й корпус дорівнюють останній версії, перевіряє кожне правило набору, перш ніж торкнутися диска, ніколи не замінює наявний файл версії, потім пише файл версії, потім журнал випусків і нарешті читає версію назад завантажувачем M10-T01. Останній розділ містить невеликі файлові помічники, якими користується весь модуль.

| Частина | Що робить |
|---|---|
| `_ReleaseFile`, `_ReleaseLogFile` | форма журналу з написанням хешу й UUID, якого вимагає завантажувач |
| `release_dataset` | порядок блоку 5; повертає `Released` або None, коли нічого не змінилося |
| `_case_json` | один випадок саме в тій формі, яку читає `load_dataset` |
| `_released_document` | JSON останньої версії, лише коли її байти досі мають хеш із журналу; інакше None, що вважається зміною |
| `_read_bytes`, `_parse` | обмежене читання, що відмовляє каналам і пристроям; помилки розбору називають лише назви полів, ніколи значення чи невідомі ключі |
| `_make_folders`, `_write_whole` | обидві теки до будь-якого файлу; кожен файл замінюється цілком через `.partial` і перейменування, а `.partial` видаляється, коли запис не вдався |

Додайте в кінець файлу:

```python
# Releasing a version.


class _ReleaseFile(_File):
    version: int
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class _ReleaseLogFile(_File):
    # A canonical UUID, the only spelling `load_dataset` accepts.
    dataset_id: str = Field(
        pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
    )
    name: str
    releases: list[_ReleaseFile] = Field(min_length=1, max_length=10_000)


def release_dataset(
    cases: Sequence[EvaluationCase],
    *,
    name: str,
    corpus: CorpusPin,
    folder: Path,
    log: Path,
    today: date,
) -> Released | None:
    """Write and release the next version; None when nothing changed.

    The version file is `<folder>/<name>-v<version>.json`. It is written
    before the log, so a stop between the two leaves an unreleased file;
    the next run refuses to replace it until a person deletes it.
    """
    _check_name(name, "the dataset name")
    if not cases:
        raise InvalidReview("nothing to release: no entry passes all six checks")
    releases: list[dict[str, object]] = []
    dataset_id = str(uuid.uuid4())
    if log.exists() or log.is_symlink():
        parsed = _parse(_ReleaseLogFile, _read_bytes(log, MAX_REVIEW_FILE_BYTES), "log")
        if parsed.name != name:
            raise InvalidReview("the release log is for another dataset")
        # The loader's rules, before anything is written.
        versions = [release.version for release in parsed.releases]
        hashes = [release.sha256 for release in parsed.releases]
        if versions != list(range(1, len(versions) + 1)) or len(set(hashes)) != len(
            hashes
        ):
            raise InvalidReview("the release log must list versions 1, 2, 3, ...")
        dataset_id = parsed.dataset_id
        releases = [release.model_dump() for release in parsed.releases]
    version = len(releases) + 1
    parent = None if version == 1 else version - 1
    body = [_case_json(case) for case in cases]
    pin = {"name": corpus.name, "manifest_sha256": corpus.manifest_sha256}
    if releases:
        latest = _released_document(folder / f"{name}-v{version - 1}.json", releases)
        if latest is not None and (latest.get("corpus"), latest.get("cases")) == (
            pin,
            body,
        ):
            return None
    document = {
        "schema_version": 1,
        "dataset_id": dataset_id,
        "name": name,
        "version": version,
        "parent_version": parent,
        "created_on": today.isoformat(),
        "corpus": pin,
        "cases": body,
    }
    raw = (json.dumps(document, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    sha256 = hashlib.sha256(raw).hexdigest()
    # Every dataset rule (both splits, no leakage) before anything is written.
    try:
        EvaluationDataset(
            metadata=DatasetMetadata(
                dataset_id=EvaluationDatasetId(uuid.UUID(dataset_id)),
                name=name,
                version=version,
                parent_version=parent,
                created_on=today,
                corpus=corpus,
                sha256=sha256,
            ),
            cases=tuple(cases),
        )
    except InvalidEvaluationDataset as error:
        failure, kind = str(error), type(error)
    else:
        failure, kind = "", InvalidEvaluationDataset
    if failure:
        raise kind(failure)
    path = folder / f"{name}-v{version}.json"
    if path.exists() or path.is_symlink():
        # It may be a released version of another log; never replace it.
        raise InvalidReview(
            f"{path.name} exists but the log lists {version - 1} versions;"
            " delete it by hand if it is an unreleased leftover"
        )
    _make_folders(folder, log.parent)
    _write_whole(path, raw.decode("utf-8"))
    releases.append({"version": version, "sha256": sha256})
    log_document = {"dataset_id": dataset_id, "name": name, "releases": releases}
    _write_whole(log, json.dumps(log_document, indent=2) + "\n")
    # The proof: the released file passes every rule of the loader.
    load_dataset(path, releases=log)
    return Released(version=version, path=path, sha256=sha256, cases=len(cases))


def _case_json(case: EvaluationCase) -> dict[str, object]:
    def references(items: tuple[EvidenceReference, ...]) -> list[dict[str, str]]:
        return [{"document": r.document, "heading": r.heading} for r in items]

    return {
        "id": case.case_id,
        "split": str(case.split),
        "family": case.family,
        "question": case.question,
        "question_language": str(case.question_language),
        "evidence_language": (
            None if case.evidence_language is None else str(case.evidence_language)
        ),
        "query_class": str(case.query_class),
        "difficulty": str(case.difficulty),
        "kind": str(case.kind),
        "answerability": str(case.answerability),
        "reader": {
            "subject": case.reader.subject,
            "groups": sorted(case.reader.groups),
        },
        "expected_evidence": references(case.expected_evidence),
        "forbidden_evidence": references(case.forbidden_evidence),
        "hostile_evidence": references(case.hostile_evidence),
        "claims": [
            {"text": claim.text, "evidence": list(claim.evidence)}
            for claim in case.claims
        ],
        "origin": {
            "method": str(case.origin.method),
            "generator": case.origin.generator,
            "prompt_version": case.origin.prompt_version,
        },
        "reviewer": case.reviewer,
    }


def _released_document(
    path: Path, releases: Sequence[Mapping[str, object]]
) -> dict[str, object] | None:
    """The latest version's JSON, only if its bytes are the ones released."""
    try:
        raw = _read_bytes(path, MAX_REVIEW_FILE_BYTES)
    except InvalidReview:
        return None
    if hashlib.sha256(raw).hexdigest() != releases[-1]["sha256"]:
        return None
    document: object = json.loads(raw.decode("utf-8"))
    return cast(dict[str, object], document) if type(document) is dict else None


# Files.


def _check_name(value: str, what: str) -> None:
    try:
        CorpusPin(value, "0" * 64)
    except InvalidEvaluationDataset:
        failure = f"{what} must be lowercase words joined by hyphens"
    else:
        failure = ""
    if failure:
        raise InvalidReview(failure)


def _read_bytes(path: Path, limit: int) -> bytes:
    # A pipe would block the read; the open file must be a regular one.
    failure = ""
    raw = b""
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
        with os.fdopen(descriptor, "rb") as file:
            if not stat.S_ISREG(os.fstat(file.fileno()).st_mode):
                failure = f"{path.name} is not a regular file"
            else:
                raw = file.read(limit + 1)
    except OSError as error:
        failure = f"{path.name} cannot be read: {type(error).__name__}"
    if not failure and len(raw) > limit:
        failure = f"{path.name} is larger than {limit} bytes"
    if failure:
        raise InvalidReview(failure)
    return raw


```

Далі йде `_parse`. Перший рядок напишіть самі: `def _parse[T: BaseModel]`, а потім у тому самому рядку без пробілу `(model: type[T], raw: bytes, what: str) -> T:`. Посібник дає цей рядок словами, бо `make docs-check` прочитав би квадратні дужки, за якими йде кругла, як посилання Markdown (M10-T01 зробив так само). Під цим рядком додайте решту файлу:

```python
    # Every error is raised outside its `except`, so no parser error, which
    # holds the file's text, travels with it.
    failure = f"{what}: the file is not valid UTF-8 JSON"
    try:
        document = json.loads(raw.decode("utf-8"), parse_constant=_no_constant)
    except ValueError, RecursionError:
        pass
    else:
        try:
            return model.model_validate(document)
        except ValidationError as error:
            first = error.errors(include_input=False, include_url=False)[0]
            # An unknown key is file content too, so only field names show.
            place = ".".join(
                str(part) if isinstance(part, int) or part in _FIELDS else "<unknown>"
                for part in first["loc"]
            )
            place = place or "file"
            failure = f"{what}: {place}: {first['msg']}"
        except RecursionError:
            failure = f"{what}: the file is nested too deeply"
    raise InvalidReview(failure)


_FIELDS = frozenset(
    name
    for model in (
        _ReferenceFile,
        _ClaimFile,
        _ReaderFile,
        _OriginFile,
        _DraftFile,
        _OutcomeFile,
        _RunFile,
        _RunHeader,
        _EntryFile,
        _ReviewFile,
        _ReleaseFile,
        _ReleaseLogFile,
    )
    for name in model.model_fields
)


def _no_constant(name: str) -> None:
    raise ValueError("NaN and Infinity are not JSON")


def _make_folders(*folders: Path) -> None:
    # Both before either file, so a missing folder cannot leave a dataset
    # file written and its release unrecorded.
    failure = ""
    try:
        for folder in folders:
            folder.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        failure = f"a release folder cannot be made: {type(error).__name__}"
    if failure:
        raise InvalidReview(failure)


def _write_whole(path: Path, text: str) -> None:
    partial = path.with_name(path.name + ".partial")
    failure = ""
    try:
        with partial.open("w", encoding="utf-8") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        # A rename replaces the old file whole: a reader sees old or new.
        partial.replace(path)
    except (OSError, UnicodeEncodeError) as error:
        failure = f"{path.name} cannot be written: {type(error).__name__}"
        partial.unlink(missing_ok=True)
    if failure:
        raise InvalidReview(failure)
```

Перевірка: `uv run ruff check src/knowledge_service/evaluation_review.py` і `uv run pyright src/knowledge_service/evaluation_review.py` не повідомляють про проблеми.

## Крок 8 — Команда і цілі make

**Крок із програмуванням.**

Простими словами: цей скрипт — те, як ви користуєтеся модулем. `prepare` знаходить кожну чернетку вибраного корпусу, оновлює файл перевірки і пише робочий аркуш. `release` звіряє перевірку з поточним корпусом і пише наступну версію. Він повторно використовує код M10-T04 для читання обох корпусів, тож уривки ріжуться точно так, як тоді, коли робили чернетки.

| Частина | Що робить |
|---|---|
| `corpus_passages` | уривки `public-corpus` або `confluence` через `public_texts` чи `confluence_texts` з `generate_candidate_cases.py` (кожна спершу звіряє свій корпус із маніфестом) |
| `prepare` | створює перевірку при першому використанні (потрібен `--reviewer`), розширює її, пише робочий аркуш, друкує кількості |
| `release` | закріплює корпус за SHA-256 його маніфесту, вибирає, випускає, друкує кількості й нову версію |
| `main` | перетворює кожну відому відмову на один рядок у stderr і код виходу 1 |

Створіть `scripts/review_candidate_cases.py`:

```python
"""Review candidate Evaluation Cases, then release the kept ones.

    make eval-review ARGS="--corpus public-corpus --reviewer reviewer-one"
    make eval-release ARGS="--corpus public-corpus"

`eval-review` adds every new draft of `datasets/private/drafts/` made from
the chosen corpus to `datasets/private/reviews/<corpus>.json`, with six
checks set to `todo`, and writes `<corpus>.md` beside it: each draft still
to review, with the text of its evidence. Set each check to `pass` or
`fail` in the JSON file. `eval-release` turns the entries whose six checks
pass into the next version of `<corpus>-cases` in
`datasets/private/evaluation/` and adds its hash to the committed release
log in `datasets/evaluation/`.

Both commands are free and offline. Output is counts, IDs, and paths,
never text.
"""

import argparse
import hashlib
import sys
from datetime import UTC, datetime

from generate_candidate_cases import (
    CONFLUENCE_MANIFEST,
    DRAFTS,
    PUBLIC_MANIFEST,
    ROOT,
    confluence_texts,
    public_texts,
)

from knowledge_service.evaluation_corpus import InvalidExport
from knowledge_service.evaluation_datasets import CorpusPin, InvalidEvaluationDataset
from knowledge_service.evaluation_passages import Passage, passages
from knowledge_service.evaluation_public_corpus import InvalidPublicCorpus
from knowledge_service.evaluation_review import (
    InvalidReview,
    LoadedDraft,
    extend_review,
    load_drafts,
    load_review,
    new_review,
    of_corpus,
    release_dataset,
    save_review,
    select_cases,
    worksheet,
)

REVIEWS = ROOT / "datasets/private/reviews"
DATASETS = ROOT / "datasets/private/evaluation"
RELEASE_LOGS = ROOT / "datasets/evaluation"
MANIFESTS = {"public-corpus": PUBLIC_MANIFEST, "confluence": CONFLUENCE_MANIFEST}


def corpus_passages(corpus: str) -> tuple[Passage, ...]:
    texts = public_texts() if corpus == "public-corpus" else confluence_texts()
    return passages(texts)


def every_draft() -> list[LoadedDraft]:
    drafts: list[LoadedDraft] = []
    for path in sorted(DRAFTS.glob("*.json")):
        drafts.extend(load_drafts(path))
    return drafts


def prepare(corpus: str, reviewer: str | None) -> int:
    found = corpus_passages(corpus)
    drafts = of_corpus(every_draft(), found)
    path = REVIEWS / f"{corpus}.json"
    if path.exists():
        review = load_review(path)
    elif reviewer is None:
        sys.stderr.write("review refused: a new review needs --reviewer\n")
        return 1
    else:
        review = new_review(corpus, reviewer)
    review, added, reset = extend_review(review, drafts)
    REVIEWS.mkdir(parents=True, exist_ok=True)
    save_review(path, review)
    sheet = REVIEWS / f"{corpus}.md"
    sheet.write_text(worksheet(review, drafts, found), encoding="utf-8")
    kept = sum(1 for entry in review.entries if entry.kept)
    dropped = sum(1 for entry in review.entries if entry.dropped)
    sys.stdout.write(
        f"review: {path.relative_to(ROOT)}\n"
        f"worksheet: {sheet.relative_to(ROOT)}\n"
        f"drafts {len(drafts)}: added {added}, reset {reset} that changed\n"
        f"kept {kept}, dropped {dropped},"
        f" to review {len(review.entries) - kept - dropped}\n"
    )
    return 0


def release(corpus: str) -> int:
    found = corpus_passages(corpus)
    pin = CorpusPin(corpus, hashlib.sha256(MANIFESTS[corpus].read_bytes()).hexdigest())
    review = load_review(REVIEWS / f"{corpus}.json")
    selection = select_cases(review, every_draft(), corpus=pin, passages=found)
    name = f"{corpus}-cases"
    released = release_dataset(
        selection.cases,
        name=name,
        corpus=pin,
        folder=DATASETS,
        log=RELEASE_LOGS / f"{name}.releases.json",
        today=datetime.now(UTC).date(),
    )
    splits = {
        split: sum(1 for case in selection.cases if case.split == split)
        for split in ("dev", "test")
    }
    sys.stdout.write(
        f"kept {len(selection.cases)} (dev {splits['dev']}, test {splits['test']}),"
        f" dropped {selection.dropped}, to review {selection.todo}\n"
    )
    if released is None:
        sys.stdout.write("unchanged: the latest version holds these cases\n")
    else:
        sys.stdout.write(
            f"released {name} version {released.version}:"
            f" {released.path.relative_to(ROOT)}, sha256 {released.sha256}\n"
        )
    return 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["prepare", "release"])
    parser.add_argument("--corpus", choices=sorted(MANIFESTS), required=True)
    parser.add_argument("--reviewer")
    arguments = parser.parse_args(argv)
    try:
        if arguments.command == "prepare":
            return prepare(arguments.corpus, arguments.reviewer)
        return release(arguments.corpus)
    except (
        InvalidReview,
        InvalidEvaluationDataset,
        InvalidPublicCorpus,
        InvalidExport,
    ) as error:
        sys.stderr.write(f"review refused: {type(error).__name__}: {error}\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
```

`from generate_candidate_cases import ...` працює, бо Python ставить власну теку скрипта, `scripts/`, першою в шляху імпорту.

У `Makefile` додайте `eval-review eval-release` після `eval-drafts` у рядку `.PHONY` і додайте ці цілі після `eval-drafts`:

```makefile
eval-review: ## Add new drafts to the review file and write its worksheet (free, offline)
	uv run python scripts/review_candidate_cases.py prepare $(ARGS)

eval-release: ## Release the reviewed cases as the next dataset version (free, offline)
	uv run python scripts/review_candidate_cases.py release $(ARGS)
```

Перевірка: `make eval-review ARGS="--corpus public-corpus"` друкує `review refused: a new review needs --reviewer` і виходить з кодом 1.

## Крок 9 — Протестуйте модуль

**Крок із програмуванням.**

Простими словами: ці тести будують справжні файли запуску за допомогою фальшивого автора і фальшивого корпусу з M10-T04, а потім атакують кожну обіцянку: чернетки читаються назад, а відредаговані відхиляються; перевірку розширюють один раз і скидають, коли зміст змінюється; лише шість `pass` залишають чернетку; машинні перевірки ловлять хибний доказ; спліт стабільний; а випуск пише версію, яку приймає завантажувач, ніколи двічі й ніколи наполовину.

| Група | Що доводить |
|---|---|
| Reading drafts back | кожна чернетка повертається з назвою свого запуску; відредаговані мітки, порожні питання, невідомі поля, ID запиту з текстом, пошкоджені файли і канал відхиляються без тексту в помилці |
| Which corpus | кожну чернетку простежують до документа, з якого її зроблено, включно з чернетками без відповіді |
| Preparing the review | записи додаються один раз; вердикти й сім'ї зберігаються; змінена чернетка повертається в `todo`; файл переживає запис і читання; пошкоджені записи відхиляються тихо |
| The worksheet | чернетки, що чекають, з'являються з текстом доказу і документом-джерелом; текст уривку не може закрити свою огорожу |
| From verdicts to cases | шість `pass` залишають, один `todo` чи `fail` — ні; кожну ціль можна залишити; доказ, якому суперечить читач чи корпус, відхиляється; дві сім'ї на одному Chunk відхиляються; один ID випадку двічі відхиляється; застаріла перевірка відхиляється |
| The split | сім'я завжди отримує один спліт; приблизно 30 зі 100 сімей відкладено |
| Releasing | версія 1 завантажується; теки створюються; коли нічого не залишено, нічого не пишеться; ті самі випадки не випускаються двічі, але випускаються на новій версії корпусу; відредагований останній файл не може сховати випуск; нові випадки стають версією 2, а версія 1 лишається байт у байт; випущений файл ніколи не замінюється; пошкоджений журнал чи один спліт нічого не пишуть; журнал іншого набору відхиляється |
| Quiet | жодна помилка перевірки не повторює текст файлу і не несе попередньої помилки |

Створіть `tests/test_evaluation_review.py`:

```````python
"""Human review of drafts: verdicts, machine checks, split, and release."""

import json
import os
import tempfile
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from generation_fakes import (
    HOSTILE_DOCUMENT,
    MARKER,
    FakeWriter,
    corpus_passages,
)
from knowledge_service.evaluation_datasets import (
    CaseKind,
    CorpusPin,
    EvaluationCase,
    InvalidEvaluationDataset,
    Reader,
    Split,
    SplitLeakage,
    load_dataset,
)
from knowledge_service.evaluation_generation import generate, plan_requests
from knowledge_service.evaluation_review import (
    TEST_SHARE_PERCENT,
    Check,
    Entry,
    EvidenceMismatch,
    InvalidReview,
    LoadedDraft,
    Review,
    StaleReview,
    Verdict,
    extend_review,
    load_drafts,
    load_review,
    new_review,
    of_corpus,
    release_dataset,
    save_review,
    seeds,
    select_cases,
    split_for,
    worksheet,
)

CORPUS = CorpusPin("fake-corpus", "a" * 64)
HOSTILE = frozenset({HOSTILE_DOCUMENT})
TODAY = date(2026, 12, 7)


async def run_file(folder: Path, *, seed: int = 7) -> Path:
    """A real run file: the fake writer answers every request of a plan."""
    path = folder / f"fake-corpus-seed{seed}-n1.json"
    requests = plan_requests(
        corpus_passages(), per_target=1, seed=seed, hostile=HOSTILE
    )
    await generate(
        FakeWriter(),
        requests,
        run_file=path,
        corpus={CORPUS.name: CORPUS.manifest_sha256},
        budget_usd=Decimal(10),
        timeout_seconds=5,
    )
    return path


def judged(review: Review, verdict: Verdict, *drafts: str) -> Review:
    """The review with every check of the named drafts set to `verdict`."""
    entries = tuple(
        replace(entry, verdicts=dict.fromkeys(Check, verdict))
        if entry.draft in drafts
        else entry
        for entry in review.entries
    )
    return replace(review, entries=entries)


def prepared(drafts: tuple[LoadedDraft, ...]) -> Review:
    review, _, _ = extend_review(new_review(CORPUS.name, "reviewer-one"), drafts)
    return review


def ids(drafts: tuple[LoadedDraft, ...], target: str) -> list[str]:
    return [d.draft.draft_id for d in drafts if d.draft.target == target]


# Reading drafts back


async def test_every_draft_of_a_run_is_read_back_with_its_run_name(
    tmp_path: Path,
) -> None:
    drafts = load_drafts(await run_file(tmp_path))

    assert drafts
    assert {d.run for d in drafts} == {"fake-corpus-seed7-n1"}
    assert all(d.case_id == f"fake-corpus-seed7-n1-{d.draft.draft_id}" for d in drafts)
    assert all(d.corpus == {CORPUS.name: CORPUS.manifest_sha256} for d in drafts)
    assert len({d.sha256 for d in drafts}) == len(drafts)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("kind", "standard"),
        ("answerability", "answerable"),
        ("question", ""),
        ("target", "something-else"),
        ("reviewer", "someone"),
    ],
)
async def test_a_hand_edited_draft_is_refused(
    tmp_path: Path, field: str, value: str
) -> None:
    path = await run_file(tmp_path)
    document = json.loads(path.read_text(encoding="utf-8"))
    draft = next(
        o["draft"] for o in document["outcomes"] if o["request_id"].startswith("perm")
    )
    draft[field] = value
    path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(InvalidReview) as raised:
        load_drafts(path)

    assert MARKER not in str(raised.value)
    assert raised.value.__context__ is None


async def test_a_request_id_that_is_not_a_name_is_refused_quietly(
    tmp_path: Path,
) -> None:
    path = await run_file(tmp_path)
    document = json.loads(path.read_text(encoding="utf-8"))
    document["outcomes"][0]["request_id"] = f"{MARKER} question?"
    path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(InvalidReview) as raised:
        load_drafts(path)

    assert MARKER not in str(raised.value)


@pytest.mark.parametrize(
    "content", [b"", b"[]", b"{", b'{"format": 1}', b"\xff", b'{"a": NaN}']
)
def test_a_damaged_run_file_is_refused(tmp_path: Path, content: bytes) -> None:
    path = tmp_path / "broken.json"
    path.write_bytes(content)

    with pytest.raises(InvalidReview):
        load_drafts(path)


def test_a_pipe_in_place_of_a_run_file_is_refused_without_waiting(
    tmp_path: Path,
) -> None:
    path = tmp_path / "pipe.json"
    os.mkfifo(path)

    with pytest.raises(InvalidReview, match="not a regular file"):
        load_drafts(path)


async def test_every_draft_traces_back_to_the_document_it_was_made_from(
    tmp_path: Path,
) -> None:
    requests = plan_requests(corpus_passages(), per_target=1, seed=7, hostile=HOSTILE)
    drafts = load_drafts(await run_file(tmp_path))
    made_from = seeds(corpus_passages())

    seeded = {r.request_id: r.passages[0].document for r in requests}
    assert {d.draft.draft_id: made_from[d.draft.family] for d in drafts} == {
        d.draft.draft_id: seeded[d.draft.draft_id] for d in drafts
    }


async def test_only_drafts_of_the_chosen_corpus_are_reviewed(tmp_path: Path) -> None:
    drafts = load_drafts(await run_file(tmp_path))
    public = [p for p in corpus_passages() if p.document.startswith("kubernetes/")]

    chosen = of_corpus(drafts, public)

    assert chosen
    assert len(chosen) < len(drafts)
    assert {seeds(public)[d.draft.family] for d in chosen} == {"kubernetes/en/pods.md"}
    unanswerable = [d for d in chosen if d.draft.target == "unanswerable"]
    assert unanswerable  # no evidence, yet traced by its family


# Preparing the review


async def test_preparing_adds_a_todo_entry_once_per_draft(tmp_path: Path) -> None:
    drafts = load_drafts(await run_file(tmp_path))

    review, added, reset = extend_review(new_review(CORPUS.name, "ivan"), drafts)
    again, added_again, reset_again = extend_review(review, drafts)

    assert (added, reset) == (len(drafts), 0)
    assert (added_again, reset_again) == (0, 0)
    assert again == review
    assert all(v is Verdict.TODO for e in review.entries for v in e.verdicts.values())
    assert [e.family for e in review.entries] == [d.draft.family for d in drafts]


async def test_preparing_again_keeps_every_verdict_and_family(tmp_path: Path) -> None:
    drafts = load_drafts(await run_file(tmp_path))
    first = drafts[0].draft.draft_id
    review = judged(prepared(drafts), Verdict.PASS, first)
    review = replace(
        review,
        entries=(replace(review.entries[0], family="pods-basics"), *review.entries[1:]),
    )

    again, added, reset = extend_review(review, drafts)

    assert again == review
    assert (added, reset) == (0, 0)


async def test_a_changed_draft_starts_again_from_todo(tmp_path: Path) -> None:
    path = await run_file(tmp_path)
    drafts = load_drafts(path)
    review = judged(prepared(drafts), Verdict.PASS, drafts[0].draft.draft_id)
    document = json.loads(path.read_text(encoding="utf-8"))
    document["outcomes"][0]["draft"]["difficulty"] = "hard"
    path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    changed = load_drafts(path)

    with pytest.raises(StaleReview, match="changed after it was reviewed"):
        select_cases(review, changed, corpus=CORPUS, passages=corpus_passages())
    again, added, reset = extend_review(review, changed)

    assert (added, reset) == (0, 1)
    assert not again.entries[0].kept
    assert again.entries[0].draft_sha256 == changed[0].sha256


async def test_the_review_file_round_trips(tmp_path: Path) -> None:
    drafts = load_drafts(await run_file(tmp_path))
    review = judged(prepared(drafts), Verdict.FAIL, drafts[1].draft.draft_id)
    path = tmp_path / "review.json"

    save_review(path, review)

    assert load_review(path) == review


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("natural", "ok"),
        ("family", "Not A Name"),
        ("draft_sha256", "x"),
        (MARKER, "pass"),
        ("split", None),
        ("run", "\ud800"),
        ("draft", f"{MARKER} question"),
    ],
)
async def test_a_damaged_review_entry_is_refused_quietly(
    tmp_path: Path, key: str, value: str | None
) -> None:
    drafts = load_drafts(await run_file(tmp_path))
    path = tmp_path / "review.json"
    save_review(path, prepared(drafts))
    document = json.loads(path.read_text(encoding="utf-8"))
    if value is None:
        del document["entries"][0][key]
    else:
        document["entries"][0][key] = value
    path.write_text(json.dumps(document), encoding="utf-8")

    with pytest.raises(InvalidReview) as raised:
        load_review(path)

    assert MARKER not in str(raised.value)


async def test_a_draft_reviewed_twice_is_refused(tmp_path: Path) -> None:
    drafts = load_drafts(await run_file(tmp_path))
    path = tmp_path / "review.json"
    save_review(path, prepared(drafts))
    document = json.loads(path.read_text(encoding="utf-8"))
    document["entries"].append(document["entries"][0])
    path.write_text(json.dumps(document), encoding="utf-8")

    with pytest.raises(InvalidReview, match="reviewed twice"):
        load_review(path)


# The worksheet


async def test_the_worksheet_shows_each_pending_draft_beside_its_evidence(
    tmp_path: Path,
) -> None:
    drafts = load_drafts(await run_file(tmp_path))
    done = drafts[0].draft.draft_id
    review = judged(prepared(drafts), Verdict.PASS, done)

    sheet = worksheet(review, drafts, corpus_passages())

    assert f"{len(drafts) - 1} drafts to review." in sheet
    assert f"/ {done}\n" not in sheet
    assert "Хто погоджує платіж" in sheet
    assert MARKER in sheet  # the Passage text a person must read
    assert "Forbidden 0:" in sheet
    assert "Hostile 0:" in sheet
    assert "- Made from: `confluence/200`" in sheet


def test_passage_text_cannot_close_its_own_fence() -> None:
    from knowledge_service.evaluation_review import (
        _fenced,  # pyright: ignore[reportPrivateUsage]
    )

    lines = _fenced("before\n`````\n## Not a heading")

    assert lines[0] == "``````text"
    assert lines[-1] == "``````"


# From verdicts to cases


async def test_only_drafts_with_six_passing_checks_become_cases(
    tmp_path: Path,
) -> None:
    drafts = load_drafts(await run_file(tmp_path))
    keep, drop, *rest = [d.draft.draft_id for d in drafts]
    review = judged(judged(prepared(drafts), Verdict.PASS, keep), Verdict.FAIL, drop)
    one_short = replace(
        review.entries[2],
        verdicts={**dict.fromkeys(Check, Verdict.PASS), Check.SPLIT: Verdict.TODO},
    )
    review = replace(
        review, entries=(*review.entries[:2], one_short, *review.entries[3:])
    )

    selection = select_cases(review, drafts, corpus=CORPUS, passages=corpus_passages())

    assert [c.case_id for c in selection.cases] == [f"fake-corpus-seed7-n1-{keep}"]
    assert selection.cases[0].reviewer == "reviewer-one"
    assert selection.cases[0].split is split_for(selection.cases[0].family)
    assert (selection.dropped, selection.todo) == (1, len(rest))


async def test_every_target_can_be_kept_when_its_evidence_fits_its_reader(
    tmp_path: Path,
) -> None:
    drafts = load_drafts(await run_file(tmp_path))
    review = judged(prepared(drafts), Verdict.PASS, *[d.draft.draft_id for d in drafts])

    selection = select_cases(review, drafts, corpus=CORPUS, passages=corpus_passages())

    assert len(selection.cases) == len(drafts)
    kinds = {case.kind for case in selection.cases}
    assert kinds == {CaseKind.STANDARD, CaseKind.PERMISSION, CaseKind.INJECTION}


async def test_a_family_the_reviewer_gives_moves_the_case_with_it(
    tmp_path: Path,
) -> None:
    drafts = load_drafts(await run_file(tmp_path))
    first = drafts[0].draft.draft_id
    review = judged(prepared(drafts), Verdict.PASS, first)
    review = replace(
        review,
        entries=(
            replace(review.entries[0], family="pods-restarts"),
            *review.entries[1:],
        ),
    )

    case = select_cases(
        review, drafts, corpus=CORPUS, passages=corpus_passages()
    ).cases[0]

    assert case.family == "pods-restarts"
    assert case.split is split_for("pods-restarts")


@pytest.mark.parametrize(
    ("target", "reader", "message"),
    [
        (
            "same-language",
            Reader("evaluation-reader", frozenset({"/other"})),
            "must see",
        ),
        (
            "permission",
            Reader("evaluation-reader", frozenset({"/treasury"})),
            "must not",
        ),
        ("injection", Reader("evaluation-reader"), "must see"),
    ],
)
async def test_evidence_the_reader_contradicts_is_refused(
    tmp_path: Path, target: str, reader: Reader, message: str
) -> None:
    drafts = load_drafts(await run_file(tmp_path))
    # A Ukrainian draft: its evidence belongs to a group.
    chosen = next(
        d
        for d in drafts
        if d.draft.target == target and d.draft.question_language == "uk"
    )
    edited = tuple(
        replace(d, draft=replace(d.draft, reader=reader)) if d is chosen else d
        for d in drafts
    )
    review = judged(prepared(edited), Verdict.PASS, chosen.draft.draft_id)

    with pytest.raises(EvidenceMismatch, match=message) as raised:
        select_cases(review, edited, corpus=CORPUS, passages=corpus_passages())

    assert chosen.case_id in str(raised.value)


async def test_evidence_the_corpus_no_longer_holds_is_refused(tmp_path: Path) -> None:
    drafts = load_drafts(await run_file(tmp_path))
    chosen = next(d for d in drafts if d.draft.target == "same-language")
    review = judged(prepared(drafts), Verdict.PASS, chosen.draft.draft_id)
    # The Document is still there, but its heading was renamed since.
    gone = chosen.draft.expected_evidence[0]
    passages = [p for p in corpus_passages() if p.reference != gone]

    with pytest.raises(EvidenceMismatch, match="finds no Passage"):
        select_cases(review, drafts, corpus=CORPUS, passages=passages)


async def test_two_families_expecting_one_chunk_are_refused(tmp_path: Path) -> None:
    drafts = load_drafts(await run_file(tmp_path))
    first = next(d for d in drafts if d.draft.expected_evidence)
    # A second draft about the same Chunk, from another run of the plan.
    twin = replace(first, draft=replace(first.draft, draft_id="twin-en-001"))
    both = (*drafts, twin)
    review = judged(prepared(both), Verdict.PASS, first.draft.draft_id, "twin-en-001")
    split_apart = replace(
        review,
        entries=tuple(
            replace(e, family="another-family") if e.draft == "twin-en-001" else e
            for e in review.entries
        ),
    )

    with pytest.raises(SplitLeakage, match="give them one family"):
        select_cases(split_apart, both, corpus=CORPUS, passages=corpus_passages())

    kept = select_cases(review, both, corpus=CORPUS, passages=corpus_passages())
    assert len({case.split for case in kept.cases}) == 1


async def test_two_kept_drafts_with_one_case_id_are_refused(tmp_path: Path) -> None:
    drafts = load_drafts(await run_file(tmp_path))
    first = drafts[0]
    # Run "r-same" + draft "language-en-001" spells the same ID as run "r" +
    # draft "same-language-en-001".
    twin = replace(
        first,
        run=f"{first.run}-same",
        draft=replace(first.draft, draft_id=first.draft.draft_id.removeprefix("same-")),
    )
    assert twin.case_id == first.case_id
    both = (*drafts, twin)
    review = judged(
        prepared(both), Verdict.PASS, first.draft.draft_id, twin.draft.draft_id
    )

    with pytest.raises(InvalidReview, match="another kept draft has case ID"):
        select_cases(review, both, corpus=CORPUS, passages=corpus_passages())


async def test_a_review_that_no_longer_fits_its_drafts_is_refused(
    tmp_path: Path,
) -> None:
    drafts = load_drafts(await run_file(tmp_path))
    review = judged(prepared(drafts), Verdict.PASS, drafts[0].draft.draft_id)

    with pytest.raises(StaleReview, match="no run file holds"):
        select_cases(review, drafts[1:], corpus=CORPUS, passages=corpus_passages())
    public = [p for p in corpus_passages() if p.document.startswith("kubernetes/")]
    from_payments = next(
        d.draft.draft_id for d in drafts if d.draft.family not in seeds(public)
    )
    with pytest.raises(EvidenceMismatch, match="made from another corpus"):
        select_cases(
            judged(prepared(drafts), Verdict.PASS, from_payments),
            drafts,
            corpus=CORPUS,
            passages=public,
        )
    with pytest.raises(StaleReview, match="another corpus version"):
        select_cases(
            review,
            drafts,
            corpus=CorpusPin(CORPUS.name, "b" * 64),
            passages=corpus_passages(),
        )
    with pytest.raises(InvalidReview, match="another corpus"):
        select_cases(
            replace(review, corpus="public-corpus"),
            drafts,
            corpus=CORPUS,
            passages=corpus_passages(),
        )


# The split


@given(st.text(min_size=1, max_size=40))
def test_a_family_always_gets_the_same_split(family: str) -> None:
    assert split_for(family) is split_for(family)


def test_about_three_in_ten_families_are_held_out() -> None:
    held_out = sum(split_for(f"family-{n}") is Split.TEST for n in range(2_000))

    assert abs(held_out / 2_000 - TEST_SHARE_PERCENT / 100) < 0.03


# Releasing


def cases_in_both_splits(drafts: tuple[LoadedDraft, ...]) -> tuple[EvaluationCase, ...]:
    """Kept cases with one family per case, chosen to land in both splits."""
    families = [f"family-{n}" for n in range(50)]
    test = next(f for f in families if split_for(f) is Split.TEST)
    dev = next(f for f in families if split_for(f) is Split.DEV)
    unanswerable = [d for d in drafts if d.draft.target == "unanswerable"]
    return tuple(
        replace(
            d.draft,
            draft_id=d.case_id,
            family=family,
            question=f"Question {n} for the release?",
        ).as_case(split=split_for(family), reviewer="reviewer-one")
        for n, (d, family) in enumerate(zip(unanswerable, (test, dev), strict=True))
    )


async def test_a_release_writes_a_version_the_loader_accepts(tmp_path: Path) -> None:
    cases = cases_in_both_splits(load_drafts(await run_file(tmp_path)))
    folder, log = tmp_path / "private", tmp_path / "fake-corpus-cases.releases.json"

    released = release_dataset(
        cases,
        name="fake-corpus-cases",
        corpus=CORPUS,
        folder=folder,
        log=log,
        today=TODAY,
    )

    assert released is not None
    assert released.version == 1
    dataset = load_dataset(released.path, releases=log)
    assert dataset.cases == cases
    assert dataset.metadata.parent_version is None
    assert dataset.metadata.corpus == CORPUS
    assert MARKER not in log.read_text(encoding="utf-8")


async def test_a_release_makes_the_folders_it_needs(tmp_path: Path) -> None:
    cases = cases_in_both_splits(load_drafts(await run_file(tmp_path)))
    log = tmp_path / "datasets" / "evaluation" / "log.json"

    released = release_dataset(
        cases,
        name="fake-corpus-cases",
        corpus=CORPUS,
        folder=tmp_path / "private" / "evaluation",
        log=log,
        today=TODAY,
    )

    assert released is not None
    assert load_dataset(released.path, releases=log).cases == cases


def test_nothing_kept_is_refused_before_any_write(tmp_path: Path) -> None:
    with pytest.raises(InvalidReview, match="nothing to release"):
        release_dataset(
            (),
            name="fake-corpus-cases",
            corpus=CORPUS,
            folder=tmp_path / "private",
            log=tmp_path / "log.json",
            today=TODAY,
        )

    assert list(tmp_path.iterdir()) == []


async def test_the_same_cases_are_not_released_twice(tmp_path: Path) -> None:
    cases = cases_in_both_splits(load_drafts(await run_file(tmp_path)))
    where = {"folder": tmp_path / "private", "log": tmp_path / "log.json"}
    first = release_dataset(
        cases, name="fake-corpus-cases", corpus=CORPUS, today=TODAY, **where
    )
    log_before = where["log"].read_bytes()

    again = release_dataset(
        cases, name="fake-corpus-cases", corpus=CORPUS, today=TODAY, **where
    )

    assert first is not None
    assert again is None
    assert where["log"].read_bytes() == log_before


async def test_new_cases_become_the_next_version_and_the_old_one_stays(
    tmp_path: Path,
) -> None:
    cases = cases_in_both_splits(load_drafts(await run_file(tmp_path)))
    where = {"folder": tmp_path / "private", "log": tmp_path / "log.json"}
    first = release_dataset(
        cases[:2], name="fake-corpus-cases", corpus=CORPUS, today=TODAY, **where
    )
    assert first is not None
    first_bytes = first.path.read_bytes()
    more = (*cases, replace(cases[0], case_id="extra-case", question="One more?"))

    second = release_dataset(
        more, name="fake-corpus-cases", corpus=CORPUS, today=TODAY, **where
    )

    assert second is not None
    assert second.version == 2
    assert first.path.read_bytes() == first_bytes
    old = load_dataset(first.path, releases=where["log"])
    new = load_dataset(second.path, releases=where["log"])
    assert new.metadata.parent_version == 1
    assert new.metadata.dataset_id == old.metadata.dataset_id


async def test_a_released_version_is_never_replaced(tmp_path: Path) -> None:
    cases = cases_in_both_splits(load_drafts(await run_file(tmp_path)))
    folder = tmp_path / "private"
    first = release_dataset(
        cases,
        name="fake-corpus-cases",
        corpus=CORPUS,
        folder=folder,
        log=tmp_path / "log.json",
        today=TODAY,
    )
    assert first is not None
    before = first.path.read_bytes()

    # The log was lost, for example by switching branches.
    with pytest.raises(InvalidReview, match="exists but the log lists 0 versions"):
        release_dataset(
            cases,
            name="fake-corpus-cases",
            corpus=CORPUS,
            folder=folder,
            log=tmp_path / "elsewhere.json",
            today=date(2027, 1, 1),
        )

    assert first.path.read_bytes() == before
    assert not (tmp_path / "elsewhere.json").exists()


@pytest.mark.parametrize(
    "log",
    [
        {"releases": [{"version": 7, "sha256": "a" * 64}]},
        {"releases": [{"version": 1, "sha256": "zz"}]},
        {
            "releases": [
                {"version": 1, "sha256": "a" * 64},
                {"version": 2, "sha256": "a" * 64},
            ]
        },
        {"releases": []},
        {"dataset_id": "nope"},
        {"dataset_id": "\udfff"},
    ],
)
async def test_a_damaged_release_log_writes_nothing(
    tmp_path: Path, log: dict[str, object]
) -> None:
    cases = cases_in_both_splits(load_drafts(await run_file(tmp_path)))
    document = {
        "dataset_id": "00000000-0000-4000-8000-000000000000",
        "name": "fake-corpus-cases",
        "releases": [{"version": 1, "sha256": "a" * 64}],
        **log,
    }
    path = tmp_path / "log.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    before = path.read_bytes()

    with pytest.raises(InvalidReview):
        release_dataset(
            cases,
            name="fake-corpus-cases",
            corpus=CORPUS,
            folder=tmp_path / "private",
            log=path,
            today=TODAY,
        )

    assert not (tmp_path / "private").exists()
    assert path.read_bytes() == before


async def test_the_same_cases_on_a_new_corpus_version_are_released(
    tmp_path: Path,
) -> None:
    cases = cases_in_both_splits(load_drafts(await run_file(tmp_path)))
    where = {"folder": tmp_path / "private", "log": tmp_path / "log.json"}
    release_dataset(
        cases, name="fake-corpus-cases", corpus=CORPUS, today=TODAY, **where
    )
    newer = CorpusPin(CORPUS.name, "b" * 64)

    second = release_dataset(
        cases, name="fake-corpus-cases", corpus=newer, today=TODAY, **where
    )

    assert second is not None
    assert load_dataset(second.path, releases=where["log"]).metadata.corpus == newer


async def test_an_edited_latest_version_does_not_hide_a_release(
    tmp_path: Path,
) -> None:
    cases = cases_in_both_splits(load_drafts(await run_file(tmp_path)))
    where = {"folder": tmp_path / "private", "log": tmp_path / "log.json"}
    first = release_dataset(
        cases[:2], name="fake-corpus-cases", corpus=CORPUS, today=TODAY, **where
    )
    assert first is not None
    more = (*cases, replace(cases[0], case_id="extra-case", question="One more?"))
    # Someone pastes the new cases into the released file by hand.
    edited = json.loads(first.path.read_text(encoding="utf-8"))
    elsewhere = release_dataset(
        more,
        name="fake-corpus-cases",
        corpus=CORPUS,
        folder=tmp_path / "other",
        log=tmp_path / "other.json",
        today=TODAY,
    )
    assert elsewhere is not None
    edited["cases"] = json.loads(elsewhere.path.read_text(encoding="utf-8"))["cases"]
    first.path.write_text(json.dumps(edited, ensure_ascii=False), encoding="utf-8")

    second = release_dataset(
        more, name="fake-corpus-cases", corpus=CORPUS, today=TODAY, **where
    )

    assert second is not None
    assert second.version == 2


async def test_a_release_without_both_splits_writes_nothing(tmp_path: Path) -> None:
    cases = cases_in_both_splits(load_drafts(await run_file(tmp_path)))
    folder, log = tmp_path / "private", tmp_path / "log.json"

    with pytest.raises(InvalidEvaluationDataset, match="every split"):
        release_dataset(
            cases[:1],
            name="fake-corpus-cases",
            corpus=CORPUS,
            folder=folder,
            log=log,
            today=TODAY,
        )

    assert not folder.exists()
    assert not log.exists()


async def test_a_release_log_of_another_dataset_is_refused(tmp_path: Path) -> None:
    cases = cases_in_both_splits(load_drafts(await run_file(tmp_path)))
    where = {"folder": tmp_path / "private", "log": tmp_path / "log.json"}
    release_dataset(
        cases, name="fake-corpus-cases", corpus=CORPUS, today=TODAY, **where
    )

    with pytest.raises(InvalidReview, match="another dataset"):
        release_dataset(cases, name="other-cases", corpus=CORPUS, today=TODAY, **where)


# Quiet


@settings(max_examples=30, deadline=None)
@given(
    st.sampled_from(["natural", "family", "draft_sha256", "corpus", "reviewer"]),
    st.sampled_from([f"{MARKER}_1", f"{MARKER} Хто погоджує", f"<{MARKER}>"]),
)
def test_no_review_error_repeats_text_from_the_file(field: str, text: str) -> None:
    entry = {
        "run": "r",
        "draft": "d",
        "draft_sha256": "0" * 64,
        "family": "f",
        **{str(check): "todo" for check in Check},
    }
    document: dict[str, object] = {"format": 1, "corpus": "c", "reviewer": "r"}
    if field in entry:
        entry[field] = text
    else:
        document[field] = text
    document["entries"] = [entry]
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "review.json"
        path.write_text(json.dumps(document), encoding="utf-8")

        with pytest.raises(InvalidReview) as raised:
            load_review(path)

    assert MARKER not in str(raised.value)
    assert raised.value.__context__ is None


def test_an_entry_is_kept_only_when_every_check_passes() -> None:
    passing = dict.fromkeys(Check, Verdict.PASS)
    entry = Entry("r", "d", "0" * 64, "f", passing)

    assert entry.kept
    for check in Check:
        one_todo = Entry("r", "d", "0" * 64, "f", {**passing, check: Verdict.TODO})
        one_fail = Entry("r", "d", "0" * 64, "f", {**passing, check: Verdict.FAIL})
        assert not one_todo.kept
        assert not one_todo.dropped
        assert not one_fail.kept
        assert one_fail.dropped
```````

Перевірка: `uv run pytest -q tests/test_evaluation_review.py` повідомляє `60 passed`.

## Крок 10 — Перевірте справжні чернетки і випустіть набір

**У цьому кроці програмування немає**, крім одного розділу документації.

Цей крок — сама людська перевірка. Інструмент лише ускладнює пропуск перевірки; судження — ваше. Розраховуйте на дві–чотири хвилини на чернетку.

1. Підготуйте: `make eval-review ARGS="--corpus public-corpus --reviewer <your-pseudonym>"`. Псевдонім — малі слова через дефіс, ніколи не ваше справжнє ім'я.
2. Відкрийте `datasets/private/reviews/public-corpus.md` і поруч `datasets/private/reviews/public-corpus.json`.
3. Для кожної чернетки дайте відповідь на шість перевірок із блоку 1 у JSON-файлі, значенням `"pass"` або `"fail"`:
   - `natural`: чи набрав би це колега? Питання про заголовок на кшталт «What's next» — `fail`.
   - `evidence`: чи містить текст доказу відповідь? Для чернетки без відповіді пошукайте в корпусі ключові слова питання (наприклад, `grep -ril "eviction" datasets/external/public-corpus/`); якщо якась сторінка відповідає — `fail`.
   - `claims`: чи кожне твердження правдиве за доказом, на який посилається, і чи потрібне для повної відповіді?
   - `permissions`: для читача без груп і публічного доказу — `pass`. Для випадку доступу переконайтеся, що група читача не є групою сторінки.
   - `languages`: чи справді питання написано позначеною мовою, і доказ теж?
   - `split`: якщо дві чернетки про одне й те саме з різних сторінок або є перекладами одна одної, дайте їм ту саму `family`, потім `pass`.
4. Запустіть `make eval-review` знову (тепер без `--reviewer`). Робочий аркуш зменшується до чернеток, що ще `todo`.
5. Випустіть: `make eval-release ARGS="--corpus public-corpus"`. Очікуйте `kept N (dev a, test b)` і `released public-corpus-cases version 1`. Якщо видно `every split needs at least one case`, усі залишені сім'ї потрапили в один спліт: спершу перевірте більше чернеток.
6. Запустіть випуск знову. Очікуйте `unchanged`.
7. Перевірка перед комітом: `git status` показує `datasets/evaluation/public-corpus-cases.releases.json` і нічого з `datasets/private/`.

**До приблизно 200 випадків.** Ціль у `docs/evaluation.md` — приблизно 200 перевірених випадків по обох корпусах, а в M10-T04 приблизно чотири з десяти відповідей відхилили ще до перевірки. Нарощуйте набір партіями: згенеруйте більше чернеток з новим зерном (`make eval-drafts ARGS="--per-target 3 --seed 2"`, приблизно $0.03 для публічного корпусу; ваш приватний запуск Confluence починаєте ви), перевірте їх і випустіть знову. Кожен випуск — нова версія. Зробіть те саме з `--corpus confluence` для українського корпусу. Урок завершено з вашою першою випущеною версією; запишіть, скільки випадків вона містить і скільки лишилося до цілі.

Додайте цей розділ у `docs/evaluation.md` безпосередньо перед `## Metrics`:

```markdown
### Human verification

A person decides which drafts become Evaluation Cases. `knowledge_service.evaluation_review` and two commands carry it out:

1. **Prepare.** `make eval-review ARGS="--corpus public-corpus --reviewer <pseudonym>"` reads every run file in `datasets/private/drafts/`, keeps the drafts made from the chosen corpus (traced through the family M10-T04 derives from the seed Document), and adds each new one to `datasets/private/reviews/<corpus>.json` with six checks set to `todo`: `natural`, `evidence`, `claims`, `permissions`, `languages`, and `split`. Each entry stores the SHA-256 of the draft's content; an entry whose draft changed goes back to `todo`. The worksheet `<corpus>.md` beside it shows every draft still to review with the text of its evidence.
2. **Review.** The reviewer sets each check to `pass` or `fail` and may give related drafts one family. A draft is kept only when all six checks pass.
3. **Release.** `make eval-release ARGS="--corpus public-corpus"` refuses a review that names a missing or changed draft (`StaleReview`) and turns each kept draft into an `EvaluationCase` with the reviewer's pseudonym. The split comes from the family: `test` when the first 8 bytes of the family's SHA-256, modulo 100, are below 30, so a family never changes split and nobody chooses the held-out cases. Against the corpus as it is now, every reference must find one Passage, the reader must see the expected and hostile evidence and must not see the forbidden evidence (`EvidenceMismatch`), and two kept cases expecting one Chunk must share a family (`SplitLeakage`). After every dataset rule passes in memory, the next version `<corpus>-cases-v<N>.json` is written to `datasets/private/evaluation/`, its hash is added to the committed `datasets/evaluation/<corpus>-cases.releases.json`, and the file is read back with `load_dataset`. When the kept cases equal the latest version's, nothing is written.

Both commands are offline and free. Their output and errors hold counts, IDs, checks, and hashes, never text. The calibration of 30–50 cases by a second bilingual reviewer is not built yet.
```

Перевірка: `make docs-check` проходить.

## Крок 11 — Запустіть перевірки й навмисно зламайте код

**У цьому кроці програмування немає.**

Цей крок доводить, що тести бачать відмови, які обіцяють ловити. Робіть кожну поломку по черзі, запускайте файл тестів із `PYTHONDONTWRITEBYTECODE=1` (щоб Python не міг узяти старий байт-код), переконайтеся, що названий тест падає, потім скасуйте поломку.

| Поломка (у `evaluation_review.py`) | Тест, що має впасти |
|---|---|
| `return all(self.verdicts[check] is Verdict.PASS for check in Check)` → `any(` замість `all(` | `test_an_entry_is_kept_only_when_every_check_passes` |
| `if loaded.sha256 != entry.draft_sha256:` → `if False:` у `select_cases` | `test_a_changed_draft_starts_again_from_todo` |
| видаліть `_check_visibility(case, group_of)` у `select_cases` | `test_evidence_the_reader_contradicts_is_refused` |
| видаліть `_check_shared_evidence(cases)` у `select_cases` | `test_two_families_expecting_one_chunk_are_refused` |
| `_make_folders(folder, log.parent)` → `_make_folders(folder)` | `test_a_release_makes_the_folders_it_needs` |
| `if path.exists() or path.is_symlink():` → `if False:` у `release_dataset` | `test_a_released_version_is_never_replaced` |
| `if labels != (item.query_class, item.kind, item.answerability):` → `if False:` | `test_a_hand_edited_draft_is_refused` |

Кожен рядок перевірено під час підготовки уроку: названий тест, а іноді ще один-два з тієї ж групи, впали.

Потім запустіть перевірки: `make format-check`, `make lint`, `make typecheck`, `make test-unit`, `make docs-check`, `git diff --check` і `pre-commit run --files` на кожному новому і зміненому файлі (спершу додайте нові файли через `git add -N`, щоб хуки їх побачили). Інтеграційний тест не потрібен: тут нічого не торкається PostgreSQL чи Redis.

Напишіть файл доказів `docs/evidence/M10-T05-run-human-case-verification.md`: інваріант, очікувана відмова і відповідальні з кроку 1; що змінилося; кількості перевірки (залишено, відкинуто за перевіркою, ще до перевірки); вивід випуску і хеш журналу випусків; повторний запуск; поломки; перевірки; відомі обмеження. Лише кількості, ID і хеші, ніколи питання чи твердження.

## Чек-лист завершення

- [ ] `src/knowledge_service/evaluation_review.py` і `scripts/review_candidate_cases.py` існують; ruff і pyright нічого не повідомляють.
- [ ] `make eval-review` і `make eval-release` є в `Makefile` і в його рядку `.PHONY`.
- [ ] `tests/test_evaluation_review.py` проходить: 60 passed.
- [ ] Ви перевірили кожну чернетку свого запуску public-corpus, кожну з шістьма явними відповідями.
- [ ] `make eval-release` випустив версію 1, а повторний запуск надрукував `unchanged`.
- [ ] `datasets/evaluation/public-corpus-cases.releases.json` готовий до коміту; нічого з `datasets/private/` не видно в `git status`.
- [ ] Кожну навмисну поломку спіймав її тест.
- [ ] `docs/evaluation.md` має розділ «Human verification», і `make docs-check` проходить.
- [ ] Файл доказів містить лише кількості, ID і хеші.
- [ ] Усі перевірки проходять: форматування, lint, типи, модульні тести, документація, хуки.

Коли завершите, поділіться реалізацією, кількостями перевірки або будь-якою помилкою, і я перегляну.

## Питання для роздумів

1. Згадайте одну чернетку, якій ви поставили `pass` у кроці 10. Яка з шести перевірок забрала найбільше часу і на що ви дивилися, щоб вирішити?
2. Ви виправляєте одрук у питанні просто у файлі запуску вже після перевірки. Що зробить `make eval-release`, а потім `make eval-review`, і чому така поведінка безпечна?
3. Колега хоче вибирати вручну, які випадки йдуть у `test`, «щоб була добра суміш». Що може піти не так у версії 1, а що — у версії 3?
4. Дві залишені чернетки питають про той самий Chunk, одна англійською, друга українською, і ви дали їм різні сім'ї. Що зробить випуск і як налаштування на одній з них завищило б оцінку другої, якби випуск це дозволив?
5. Ваш випадок доступу пройшов перевірку. Потім хтось переносить його сторінку в публічний розділ карти доступу й імпортує корпус знову. Що станеться при наступному випуску і яка частина коду це помітить?
6. Що показало б, що цей дизайн хибний? Наприклад: який висновок ви зробили б, якби після місяця випусків оцінки спліту `test` постійно росли, а користувачі не бачили жодного покращення, або якби більшість рецензентів ставила `pass` на всі шість перевірок за десять секунд на чернетку?
