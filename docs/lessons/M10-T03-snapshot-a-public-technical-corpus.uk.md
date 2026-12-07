# M10-T03 — Знімок публічного технічного корпусу

English version: [M10-T03-snapshot-a-public-technical-corpus.md](M10-T03-snapshot-a-public-technical-corpus.md)

Завдання: [M10-T03 — Snapshot a public technical corpus](../curriculum/milestones/M10-evaluation-and-observability/M10-T03-snapshot-a-public-technical-corpus.md)

## Що ви зробите

M10-T02 дав оцінюванню український корпус, але кожна його сторінка приватна і про банківську справу. Цей урок додає другий корпус, який може відтворити будь-хто: справжню документацію програмного забезпечення англійською та українською, під ліцензією, що це дозволяє. Ви оберете 22 сторінки документації Kubernetes, закріпите кожну за її точними байтами на одному коміті Git і напишете команду завантаження, яка відтворює саме ці 44 файли на будь-якій машині.

Конкретний приклад. Колега клонує репозиторій наступного місяця і запускає `make public-corpus`:

```text
snapshot verified: 44 Documents, 45 downloaded, 0 already present
```

Тепер у колеги ті самі 44 сторінки, що й у вас, байт у байт, плюс текст ліцензії та файл з атрибуцією. Повторний запуск показує `0 downloaded, 45 already present` і не робить жодного мережевого запиту. Якби GitHub колись віддав хоч один інший байт закріпленого файлу, команда зупинилася б з `ChangedFile: kubernetes/uk/concepts/overview/components.md: the download differs from the manifest` і нічого не записала б для цього файлу.

У цьому уроці є програмування. Кроки 3, 4 і 5 пишуть модуль, його тести та команду. Кроки 1 і 2 — це читання та вибір сторінок, крок 6 створює маніфест і запускає завантаження, а крок 7 запускає перевірки й навмисно їх ламає.

| Що просить завдання | Де це зроблено |
|---|---|
| Назвати інваріант, очікувану помилку та хто відповідає за повтори й авторизацію | Крок 1; блоки 3, 4 і 5 нижче |
| Англійська та українська документація ПЗ із чіткою ліцензією | Блок 1; крок 2 (`selection.json`) |
| Відтворюваний маніфест отримання | Блок 2; кроки 3 і 6 (`build_manifest`, `manifest.json`) |
| Не копіювати заборонені матеріали | Блок 6; крок 3 (правила ліцензій і шляхів) |
| Завантаження за контрольними сумами відтворює знімок і перелік ліцензій | Блоки 3 і 5; кроки 3 і 6 (`fetch_snapshot`, `ATTRIBUTION.md`) |
| Тести успіху, меж і типізованих відмов | Крок 4 |
| Зовнішні виклики обмежені; повтор і скасування описані явно | Блоки 4 і 5 |
| Версіоновані артефакти без приватних даних; документацію оновлено | Крок 6 |
| Що спростувало б цей дизайн | Питання для роздумів 6 |

Терміни, які знадобляться:

- **Знімок** (snapshot): незмінна копія файлів такими, якими вони були в один момент. Наш знімок — це 44 сторінки Markdown і один файл ліцензії.
- **Хеш коміту** (commit hash): назва з 40 символів, яку Git дає одному точному стану репозиторію, наприклад `ee8a16e892f40c5da58832f70c85c5cc31f852ca`. На відміну від назви гілки, як-от `main`, він ніколи не вказує на щось інше.
- **Маніфест** (manifest): закомічений файл JSON, що перелічує кожен закріплений файл з його розміром і SHA-256, але ніколи не з текстом. Як пакувальний лист: «коробка 7, 3,2 кг, пломба №A91».
- **SHA-256**: відбиток довжиною 64 символи для певних байтів. Змініть один байт — і відбиток зміниться повністю.
- **Перелік ліцензій** (license inventory): список ліцензій, які використовує корпус, кожна зі своїм файлом і відбитком цього файлу, плюс під якою ліцензією кожен Document. Тут це частина `licenses` маніфесту.
- **Ідентифікатор SPDX** (SPDX ID): стандартна коротка назва ліцензії, наприклад `CC-BY-4.0` для Creative Commons Attribution 4.0.
- **Атомарний запис** (atomic write): запис файлу так, що під його назвою видно або старий вміст, або весь новий, але ніколи половину. Ми пишемо в тимчасову назву, а потім перейменовуємо.

## Перш ніж почати

Кожен блок нижче — одне рішення, на яке спирається код: ситуація, що піде не так без цього рішення, і що ми робимо натомість. Усі числа — з запуску готового коду 6 грудня 2026 року.

### 1. Чому документація Kubernetes

**Ситуація.** M10 потрібні англійські сторінки поруч з українськими, щоб пізніші Evaluation Cases могли питати однією мовою і знаходити докази іншою. Сторінки мають бути технічними, мати чітку ліцензію і бути достатньо змістовними, щоб ставити до них справжні питання.

**Що ми знайшли.** Репозиторій сайту Kubernetes, `kubernetes/website` на GitHub, тримає кожну сторінку англійською в `content/en/docs/`. Команда волонтерів перекладає сторінки українською в `content/uk/docs/`, за тим самим шляхом. На закріпленому коміті 596 українських сторінок мають англійську сторінку за тим самим шляхом. Увесь репозиторій під однією ліцензією, Creative Commons Attribution 4.0 (`CC-BY-4.0`), яку вказано у файлі `LICENSE`.

**Прихований базовий факт.** CC BY 4.0 дозволяє будь-кому копіювати й змінювати текст, зокрема комерційно, за однієї умови: вказати авторів, назвати ліцензію, дати на неї посилання і сказати, чи ви щось змінили. Саме тому наш знімок містить файл `ATTRIBUTION.md`.

**Що ми обрали.** 22 сторінки з розділу concepts, кожну обома мовами, тобто 44 Documents. Вони охоплюють Pods, робочі навантаження, конфігурацію, безпеку, мережу, сховище, планування і трасування, від 2,4 КБ до 29 КБ кожна. Англійські разом займають 216 КБ, українські — 340 КБ: кирилична літера в UTF-8 займає два байти, тож той самий текст довший у байтах.

Аналогія: двомовний розмовник, де в обох половинах той самий номер сторінки.

### 2. Закріпити коміт, закомітити відбитки, завантажити текст

**Ситуація.** M10-T11 запускатиме Evaluation Cases на цьому корпусі. Випадок каже: «відповідь у `kubernetes/uk/concepts/workloads/pods/init-containers.md`, під цим заголовком». Це правда лише для однієї версії сторінки.

**Що станеться, якщо завантажувати з `main`.** Перекладачі змінюють сторінки щотижня:

| Момент | Ви | GitHub `main` | Ваш колега |
|---|---|---|---|
| 6 груд. | завантажуєте `main`, пишете випадки до сторінки init-containers | версія сторінки A | — |
| 20 груд. | — | перекладач переписує другий розділ сторінки | — |
| 3 січ. | — | версія сторінки B | завантажує `main`, запускає випадки |
| 3 січ. | — | — | випадок падає: його заголовка більше немає. Система погіршилася чи сторінка інша? Ніхто не скаже. |

**Прихований базовий факт.** Назва гілки — це вказівник, що рухається. Хеш коміту назавжди називає один точний стан, бо Git обчислює його з самого вмісту. GitHub віддає будь-який файл на будь-якому коміті за адресою `https://raw.githubusercontent.com/<owner>/<repo>/<commit>/<path>`. Запит з хешем коміту, а не з `main`, дає в січні ті самі байти, що й у грудні.

**Чому текст не потрапляє в Git.** Ліцензія дозволила б закомітити сторінки. Але ми комітимо лише відбитки, з трьох причин. Доказом є маніфест, і 650 КБ чужого тексту нічого до нього не додають. Закомічена копія мусила б назавжди нести атрибуцію в цьому репозиторії. І так зберігається та сама форма, що в M10-T02: дані поза Git, доказ усередині.

**Виправлення: було і стало.**

Було: нічого; ви копіювали б сторінки вручну.

Стало:

```text
datasets/public-corpus/selection.json   committed, written by you: repository, commit, license, pages
datasets/public-corpus/manifest.json    committed, written by make public-corpus-manifest: + size and SHA-256 of every file
datasets/external/public-corpus/        Git-ignored, written by make public-corpus: the 44 pages, LICENSE, ATTRIBUTION.md
```

Аналогія: бібліотечний шифр. Він називає одне видання однієї книжки, і за ним будь-хто отримає те саме видання.

### 3. Перевірити байти до запису; писати так, щоб половина файлу ніколи не мала його назви

**Ситуація.** Завантаження бере 45 файлів один за одним. Може піти не так дві речі. Завантаження може принести неправильні байти. Або ви натиснете Ctrl+C, чи впаде мережа, посеред одного файлу.

**Що станеться з наївним завантаженням** (кожну відповідь пишемо одразу в її файл):

| Момент | Завантаження | Файл на диску |
|---|---|---|
| 10:00:00 | починає 30-й файл, пише байти в міру надходження | `uk/.../ingress.md`: 4 КБ з 12 КБ |
| 10:00:01 | ви натискаєте Ctrl+C | 4 КБ під справжньою назвою |
| 10:05 | наступне завантаження: «файл існує, пропускаю» | досі 4 КБ; кожен наступний запуск бере пів сторінки |

**Прихований базовий факт.** Файл видно під його назвою з моменту, коли його відкрили на запис. Перейменування в межах однієї файлової системи атомарне: читач бачить або стару назву, або новий файл цілком, і нічого посередині. Тому ми завантажуємо в пам'ять, порівнюємо розмір і SHA-256 з маніфестом, пишемо байти в один тимчасовий файл `.partial` і лише тоді перейменовуємо його на справжню назву.

**Що ми робимо тепер:**

| Ситуація | Що робить завантаження |
|---|---|
| Файл є і збігається | залишає його, нічого не завантажує |
| Файлу немає, його змінено, або це символьне посилання | завантажує, перевіряє, замінює |
| Завантажене відрізняється від маніфесту | кидає `ChangedFile`, нічого не пише для цього файлу |
| Перервано під час завантаження | на диску ще нічого немає, бо байти поки в пам'яті |
| Перервано під час запису | `.partial` може залишитися; наступне завантаження спершу його видаляє |
| Файл, якого маніфест не перелічує | кидає `UnexpectedFile` ще до будь-якого завантаження |

Чому відмовляємо через зайвий файл, а не видаляємо його: у теці можуть бути ваші нотатки. Завантаження ніколи не видаляє файл, який створило не воно. Єдиний файл, який воно прибирає, — свій власний `.partial`.

Було і стало в коді:

```python
local.write_bytes(response.content)          # before: unchecked, visible half-written

if len(content) != pinned.size_bytes or _sha256(content) != pinned.sha256:
    raise ChangedFile(pinned.document, "the download differs from the manifest")
_write(target, pinned.local_path, content)   # after: checked, then .partial + rename
```

Аналогія: поштомат. Кур'єр кладе посилку, дверцята зачиняються, і ви ніколи не побачите в комірці напівдоставлену посилку.

### 4. Обмежити кожен зовнішній виклик

**Ситуація.** Це перший код M10, що ходить в інтернет. Завдання вимагає обмежених зовнішніх викликів: завантаження ніколи не має зависати назавжди, читати безмежне тіло відповіді чи опинитися деінде.

**Від чого захищає кожне обмеження:**

| Обмеження | Без нього |
|---|---|
| Один хост, зібраний із закріпленого репозиторію та коміту | правка маніфесту могла б змусити команду завантажувати з будь-якої адреси |
| Переспрямування не виконуються | відповідь `301 Location: https://elsewhere/...` відправила б запит на інший хост |
| Ніколи не читати більше за закріплений розмір | зламаний або ворожий сервер міг би лити гігабайти в пам'ять |
| `Accept-Encoding: identity`, а будь-яка стиснена відповідь відхиляється | див. прихований факт нижче |
| 10 секунд на з'єднання, 30 секунд на читання | мовчазний сервер тримав би команду вічно |
| 120 секунд на все завантаження | сервер, що шле один байт кожні 29 секунд, ніколи не вперся б у тайм-аут читання |
| Щонайбільше 200 Documents, кожен до 1 000 000 байтів | вибір з помилкою міг би завантажити весь сайт |

**Прихований базовий факт.** HTTP може стискати тіло відповіді gzip. Клієнт тоді розпаковує його, і кілька кілобайтів у мережі можуть за один крок стати багатьма мегабайтами. Наша межа розміру рахує байти після розпакування, тож один маленький стиснений шматок міг би стати одним величезним шматком у пам'яті ще до перевірки. Ми просимо нестиснене тіло (`identity`) і відхиляємо будь-яку відповідь, що все одно стиснена. Тоді байти в мережі — це саме ті байти, які ми рахуємо й хешуємо.

**Наскільки це погано тут.** GitHub заслуговує на довіру, тож сьогодні шкода мала. Обмеження важливі, бо маніфест — це файл, який будь-хто може змінити в pull request, і бо пізніші завдання M10 копіюватимуть цей шаблон для викликів моделей.

Межа діє під час читання, а не після:

```python
async for piece in response.aiter_bytes():
    body += piece
    if len(body) > limit:
        raise ChangedFile(document, "is larger than the manifest says")
```

Аналогія: банкомат, який видає не більше суми на картці й рахує купюру за купюрою, а не після того, як гроші вже видано.

### 5. Повтор, скасування і хто повторює спроби

**Ситуація.** Завдання питає, хто відповідає за повторні спроби і що стається при повторі (запуску знову) та скасуванні (зупинці посередині).

**Що стається при перерваному запуску і повторному**, за справжнім тестом `test_an_interrupted_fetch_resumes_where_it_stopped`:

| Момент | Завантаження | Тека |
|---|---|---|
| запуск 1 | завантажує `LICENSE`, потім англійський `components.md` | 2 файли |
| запуск 1 | англійський `init-containers.md` отримує HTTP 503 | 2 файли, немає `.partial` |
| запуск 1 | кидає `FetchFailed: kubernetes/en/concepts/workloads/pods/init-containers.md: HTTP status 503` | 2 файли, немає `ATTRIBUTION.md` |
| запуск 2 | залишає 2 файли, що збігаються, завантажує інші 3, пише `ATTRIBUTION.md` | усе на місці; `check_snapshot` проходить |

Звіт запуску 2: 3 завантажено і 2 використано повторно. Файли завантажуються в незмінному порядку: спершу ліцензія, потім Documents, відсортовані за назвою, тож усі англійські сторінки йдуть перед українськими.

**Прихований базовий факт.** Завантаження не має власного стану. Стан — це тека, а маніфест каже, якою тека має стати. Тому повторний запуск після будь-якої відмови просто доробляє решту. Ось чому в модулі ніщо не повторює спроби: за повтори відповідає людина, що запускає `make public-corpus`, і повтор — це запуск ще раз. Автоматичний цикл повторів лише приховав би відмову, яку людина має побачити, як-от зсунутий коміт чи змінений файл.

**Авторизація.** Корпус публічний. Кожен Document може читати будь-хто, тож цей урок нічого не надає і не потребує Authorization Context. Коли M10-T11 його імпортуватиме, його Source буде публічним, як тека `public/` у доповненні M10-T02.

Аналогія: список покупок з галочками. Якщо вас перервали, ви повертаєтеся і купуєте лише те, що ще без галочки.

### 6. Копіювати лише те, що покриває ліцензія

**Ситуація.** Завдання каже не копіювати заборонені матеріали. У репозиторії Kubernetes не лише сторінки: логотипи, зображення, шаблони сайту, скрипти.

**Прихований базовий факт.** CC BY 4.0 ліцензує авторське право на текст, а про решту прямо каже в розділі 2(b)(2): "Patent and trademark rights are not licensed under this Public License." Логотип Kubernetes — торговельна марка, тож ліцензія CC BY на репозиторій не дозволяє нам його використовувати. Шаблони сайту та скрипти — не документація, і вони нам не потрібні.

**Що забезпечує код:**

| Правило | Де | Що відхиляє |
|---|---|---|
| Ліцензія має бути в `APPROVED_LICENSES`, сьогодні лише `CC-BY-4.0` | `_license` | вибір чи маніфест з `CC-BY-NC-4.0`, `CC-BY-SA-4.0` чи будь-чим іншим |
| Сторінка — шлях малими літерами, що закінчується на `.md`, без крапок перед ним | `_PAGE` | `images/logo.png`, `../../LICENSE.md`, `/etc/passwd.md` |
| Сторінка завжди береться з `content/en/docs/` або `content/uk/docs/` | `page_file` | будь-яку іншу теку репозиторію |
| Кожен Document називає ліцензію з переліку | `_pinned_document` | запис Document з іншою ліцензією |

Додати ліцензію до `APPROVED_LICENSES` — це зміна коду, тож вона проходить рев'ю. Чому не дозволити `CC-BY-SA-4.0`: її умова «поширювати на тих самих умовах» стосувалася б зміненого тексту, як-от Evaluation Cases, що цитують сторінку, а це потребує окремого рішення.

Аналогія: список гостей на вході. Заходять лише ті, хто в списку, а щоб додати ім'я, потрібен господар.

### 7. Пара сторінок — не гарантований переклад

**Ситуація.** Пізніший випадок може питати українською про сторінку init-containers і чекати англійську сторінку як доказ.

**Прихований базовий факт.** Українські сторінки перекладають волонтери й оновлюють за власним графіком. Ніщо в репозиторії не фіксує, яку англійську редакцію перекладає українська сторінка. Пара має спільний шлях, але не обов'язково кожне речення.

**Що ми робимо тепер.** Маніфест записує спільне для обох файлів поле `page`, тож пари легко знайти. Міжмовний випадок, написаний у M10-T04, має перевіряти своє твердження в обох файлах, а не виводити одне з іншого. Ще українські сторінки пишуть апостроф як `ʼ` (U+02BC, апостроф-літера), як у `Podʼі`; пошук за словами має вважати його частиною слова. Лише на сторінці init-containers їх 30.

### 8. Ворожі вхідні дані отримують типізовану, тиху відмову

Незалежне рев'ю атакувало прототип 20 000 випадково зламаних маніфестів, 800 ворожими станами теки і 1 500 випадковими відповідями сервера. Ніщо не записало поза текою знімка, не зберегло неправильні байти, не прочитало далеко за межу і не поклало текст сторінки в помилку. Але воно знайшло п'ять зламів, і кожен тепер виправлено з тестом, що падав до виправлення:

- **Рядок атрибуції зі зламаним символом.** JSON може записати одиночний сурогат (`"\ud800"`), значення, яке UTF-8 не вміщує. Вибір його приймав, а завантаження потім падало з нетипізованою `UnicodeEncodeError` під час запису `ATTRIBUTION.md`. Символ `\r` в атрибуції теж проскакував повз правило «один рядок» і вставляв заголовок Markdown. Тепер атрибуція має бути друкованим текстом до 300 символів (`str.isprintable()` хибне для обох випадків).
- **Глибоко вкладений JSON.** Маніфест із 300 000 `[` ламав читач JSON з `RecursionError`. Тепер це `InvalidPublicCorpus`.
- **Дивні стани теки.** Тека з назвою `.partial`, ціль, що є файлом, або файл, який не можна прочитати, — кожне падало з сирою `OSError`. Тепер перші два відхиляються з `InvalidPublicCorpus`, а непрочитний файл вважається таким, що не збігається, тож завантаження його замінює.
- **Назви, що відрізняються лише регістром.** macOS вважає `EN` і `en`, або `attribution.md` і `ATTRIBUTION.md`, однією назвою. Файл ліцензії з назвою `EN` ламав кожне завантаження. Тепер зарезервовані назви порівнюються без урахування регістру.
- **Дрібніші прогалини.** Файл, схований у теці, яку не можна прочитати, проходив перевірку, бо перелік тихо пропускав ту теку; тепер перелік відмовляє. `"manifest_version": true` приймалося, бо в Python `True == 1`. Порожню сторінку будівник маніфесту записував, а завантажувач відхиляв; тепер будівник її відхиляє. Тайм-аут читання не обмежував завантаження, що сочиться по байту; це робить 120-секундний дедлайн.

Навмисний злам у кроці 7 теж показав корисне. Якщо прибрати перевірку байтів, змінений файл записується, але фінальна `check_snapshot` усе одно валить запуск. Злам ловлять саме тести, що кажуть «нічого не записано».

### Відомі обмеження

- **Розмітка Hugo лишається в тексті.** Сторінки містять front matter і шорткоди, як-от `{{< glossary_tooltip text="Pod" term_id="pod" >}}`. Знімок зберігає точні байти. Перетворити їх на чисті Documents — справа імпорту, коли M10-T11 завантажуватиме корпус у базу.
- **Лише одна структура джерела.** Модуль знає структуру `content/<language>/docs/` одного репозиторію. Друге публічне джерело потребувало б власного правила шляхів і власного запису в переліку.
- **Лише на GitHub.** Якби GitHub видалив репозиторій чи коміт, маніфест і далі доводив би, якими були файли, але відтворити їх не зміг би ніхто. Якщо це колись стане важливим, допоможе копія деінде.
- **Завантаження послідовні.** 45 файлів забрали 1,3 секунди. Корпусу на сотні файлів знадобилися б обмежені паралельні завантаження.
- **Байти сторінки в змінних трасування.** Повідомлення про помилки ніколи не містять тексту сторінки, але змінні функції, що впала, містять. Збирач помилок, який записує локальні змінні, захопив би їх. Сьогодні нічого в проєкті так не робить.
- **Порожні теки проходять.** Зайва порожня тека у знімку не відхиляється; у ній немає файлу, тож з неї нічого не прочитати.

## Крок 1 — Прочитати і передбачити

**У цьому кроці без програмування.**

Цей крок пов'язує урок з тим, що вже побудували M10-T01 і M10-T02, ще до того, як ви щось напишете.

Спершу прочитайте:

- `src/knowledge_service/evaluation_corpus.py`, `build_manifest` і `manifest_text`: маніфест приватного корпусу. Ваш іде за тією самою ідеєю — відсортовані ключі та ASCII, тож однаковий вхід дає однакові байти.
- `src/knowledge_service/evaluation_datasets.py`, `EvidenceReference`: Evaluation Case називає доказ шляхом у корпусі. `kubernetes/uk/concepts/overview/components.md` має відповідати його правилу шляхів.
- Дерево репозиторію на закріпленому коміті: https://github.com/kubernetes/website/tree/ee8a16e892f40c5da58832f70c85c5cc31f852ca/content/uk/docs/concepts

Потім своїми словами, до будь-яких змін, запишіть:

1. **Інваріант:** тека знімка містить рівно ті файли, які перелічує маніфест, кожен рівно з закріпленими байтами, і нічого, що не покриває перелік ліцензій.
2. **Очікувана відмова:** завантаження, що відрізняється, відсутній файл, зайвий файл або мережевий збій — кожне як типізована помилка з назвою файлу.
3. **Відповідальні:** за повтори відповідає людина, що запускає команду; корпус публічний, тож авторизації, яку треба забезпечувати, немає.

**Перевірка.** Передбачте, а в кроці 6 перевірте: скільки запитів робить другий запуск `make public-corpus`? (Нуль.)

## Крок 2 — Написати вибір

**У цьому кроці без програмування.** Ви пишете один файл даних.

Цей крок фіксує ваш вибір: який репозиторій, який коміт, яка ліцензія і які сторінки. Усе інше обчислюється з нього.

Створіть `datasets/public-corpus/selection.json`:

```json
{
  "corpus": "kubernetes-docs-en-uk",
  "repository": "https://github.com/kubernetes/website",
  "commit": "ee8a16e892f40c5da58832f70c85c5cc31f852ca",
  "license": {
    "license": "CC-BY-4.0",
    "file": "LICENSE",
    "attribution": "Kubernetes Documentation by The Kubernetes Authors, licensed under CC BY 4.0 (https://kubernetes.io/docs/)."
  },
  "pages": [
    "concepts/architecture/leases.md",
    "concepts/cluster-administration/system-traces.md",
    "concepts/configuration/configmap.md",
    "concepts/overview/components.md",
    "concepts/overview/working-with-objects/labels.md",
    "concepts/overview/working-with-objects/namespaces.md",
    "concepts/policy/limit-range.md",
    "concepts/scheduling-eviction/kube-scheduler.md",
    "concepts/scheduling-eviction/taint-and-toleration.md",
    "concepts/security/pod-security-admission.md",
    "concepts/security/rbac-good-practices.md",
    "concepts/security/secrets-good-practices.md",
    "concepts/services-networking/dns-pod-service.md",
    "concepts/services-networking/endpoint-slices.md",
    "concepts/services-networking/service-traffic-policy.md",
    "concepts/storage/dynamic-provisioning.md",
    "concepts/storage/ephemeral-volumes.md",
    "concepts/workloads/controllers/cron-jobs.md",
    "concepts/workloads/controllers/daemonset.md",
    "concepts/workloads/pods/init-containers.md",
    "concepts/workloads/pods/pod-qos.md",
    "concepts/workloads/pods/sidecar-containers.md"
  ]
}
```

Що означає кожне поле:

| Поле | Що містить |
|---|---|
| `corpus` | назва корпусу, слова малими літерами через дефіс |
| `repository` | репозиторій GitHub у вигляді `https://github.com/<owner>/<name>` |
| `commit` | повний 40-символьний хеш коміту, ніколи не назва гілки |
| `license` | ідентифікатор SPDX, назва файлу ліцензії в корені репозиторію і однорядкова атрибуція |
| `pages` | шляхи в `content/<language>/docs/`; кожен береться англійською та українською |

**Перевірка.** Відкрийте в браузері дві сторінки на закріпленому коміті, обома мовами, і переконайтеся, що вони існують. Наприклад: https://github.com/kubernetes/website/blob/ee8a16e892f40c5da58832f70c85c5cc31f852ca/content/uk/docs/concepts/workloads/pods/init-containers.md

## Крок 3 — Написати модуль

**Крок із програмуванням.**

**Простими словами.** Цей файл — уся логіка корпусу. Він читає ваш вибір і один раз завантажує кожну обрану сторінку, щоб записати її розмір і відбиток у маніфест. Після цього він може відтворити теку сторінок лише з маніфесту, залишаючи сторінку тільки тоді, коли вона збігається, і може перевірити цю теку без мережі. Він відхиляє будь-яку несхвалену ліцензію чи шлях, і кожна відмова називає файл.

Що містить файл:

| Частина | Що робить |
|---|---|
| Помилки | `InvalidPublicCorpus` для порушених правил; `UnapprovedLicense`; `ChangedFile`, `MissingFile`, `UnexpectedFile` з назвою одного файлу; `FetchFailed` для завантаження, що не повернуло файл |
| `load_selection` | читає і перевіряє `selection.json` |
| `build_manifest` | один раз завантажує кожен обраний файл, записує розмір і SHA-256 |
| `manifest_text` | єдиний запис маніфесту: відсортовані ключі, ASCII, один фінальний перенос рядка |
| `load_manifest` | читає і перевіряє маніфест; тут перевіряється кожне значення, що стає URL чи шляхом |
| `fetch_snapshot` | приводить теку у відповідність до маніфесту, завантажуючи лише відсутнє чи неправильне |
| `check_snapshot` | та сама перевірка без мережі |
| `attribution_text` | атрибуція, якої вимагає ліцензія, з джерелом кожного файлу |
| `_download` | один обмежений GET: без переспрямувань, без стиснення, межа розміру під час читання, дедлайн на все завантаження |
| `_listed`, `_bytes` | перелічують теку і читають файл, перетворюючи кожну проблему файлової системи на типізовану відмову або «не збігається» |
| `_write` | атомарний запис через `.partial` |

Створіть `src/knowledge_service/evaluation_public_corpus.py`:

```python
"""The public evaluation corpus: Kubernetes documentation in English and Ukrainian.

The Kubernetes website repository holds every documentation page in English
under `content/en/docs/` and many of them translated under `content/uk/docs/`,
all under one license (CC BY 4.0). This module pins a chosen set of those
pages at one Git commit and rebuilds exactly that set on any machine.

Two committed files describe the corpus, in `datasets/public-corpus/`:

- `selection.json`, written by a person: the repository, the commit, the
  license terms, and the pages chosen. Each page is taken in both languages.
- `manifest.json`, written by `build_manifest`: the same choice plus the
  size and SHA-256 of every file, the license file included. It is the
  license inventory: every Document names its license, and every license
  names its file and that file's hash.

The page text itself is never committed. `fetch_snapshot` downloads it into a
Git-ignored folder and keeps a file only when its bytes match the manifest.

What a caller can rely on:

- **Only approved material.** A license outside `APPROVED_LICENSES` is
  refused, and only Markdown pages under `content/en/docs/` and
  `content/uk/docs/` can be named. Images, logos, site code, and examples
  can never be fetched.
- **Exact bytes.** A file is written only after its size and SHA-256 equal
  the manifest's. A file that differs raises `ChangedFile` and writes nothing.
- **Bounded calls.** One host, one commit, no redirects, no compressed
  bodies, a timeout per read and a deadline per download, and never more
  bytes read than the manifest allows (`MAX_FILE_BYTES` while building it).
- **Safe to repeat.** A file that already matches is not downloaded again,
  and a file appears under its name only once complete. An interrupted fetch
  leaves verified files and at most one partial file, which the next fetch
  removes. Nothing here retries: running the fetch again is the retry.
- **Quiet.** Errors name Document IDs and field names, never page text.
"""

import asyncio
import contextlib
import hashlib
import json
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

MANIFEST_VERSION = 1
APPROVED_LICENSES = frozenset({"CC-BY-4.0"})
LANGUAGES = ("en", "uk")
DOCUMENT_PREFIX = "kubernetes"
MAX_DOCUMENTS = 200
MAX_FILE_BYTES = 1_000_000
REQUEST_TIMEOUT = httpx.Timeout(30.0, connect=10.0)
# The most one download may take in all, however slowly bytes trickle in.
REQUEST_DEADLINE_SECONDS = 120.0
MAX_ATTRIBUTION_CHARACTERS = 300
ATTRIBUTION_FILE = "ATTRIBUTION.md"
PARTIAL_FILE = ".partial"

_REPOSITORY = re.compile(r"https://github\.com/([A-Za-z0-9-]+)/([A-Za-z0-9_-]+)")
_COMMIT = re.compile(r"[0-9a-f]{40}")
_SHA256 = re.compile(r"[0-9a-f]{64}")
# A page path under `docs/`: lowercase segments, no dots before `.md`.
_PAGE = re.compile(r"(?:[a-z0-9_][a-z0-9_-]*/)*[a-z0-9_][a-z0-9_-]*\.md")
# A top-level file name, such as `LICENSE`.
_LICENSE_FILE = re.compile(r"[A-Za-z0-9_-]+(?:\.[A-Za-z0-9]+)?")
_CORPUS = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
# Names in the snapshot folder that the license file must not take.
_RESERVED = (ATTRIBUTION_FILE, PARTIAL_FILE, *LANGUAGES)


class InvalidPublicCorpus(ValueError):
    """The selection, the manifest, or the snapshot folder breaks a rule."""


class UnapprovedLicense(InvalidPublicCorpus):
    """The selection or the manifest names a license nobody approved."""


class SnapshotMismatch(InvalidPublicCorpus):
    """The snapshot differs from the manifest at one file."""

    def __init__(self, document: str, detail: str) -> None:
        super().__init__(f"{document}: {detail}")
        self.document = document


class ChangedFile(SnapshotMismatch):
    """A file's bytes differ from its pinned size or SHA-256."""


class MissingFile(SnapshotMismatch):
    """The manifest lists a file the snapshot folder does not have."""


class UnexpectedFile(SnapshotMismatch):
    """The snapshot folder has a file the manifest does not list."""


class FetchFailed(Exception):
    """A download did not return the file: a status, a timeout, a refusal."""

    def __init__(self, document: str, detail: str) -> None:
        super().__init__(f"{document}: {detail}")
        self.document = document


@dataclass(frozen=True, slots=True)
class LicenseTerms:
    """One license: its SPDX ID, its file in the repository, how to credit."""

    license_id: str
    file: str
    attribution: str


@dataclass(frozen=True, slots=True)
class Selection:
    """What a person chose: a repository, a commit, a license, and pages."""

    corpus: str
    repository: str
    commit: str
    license: LicenseTerms
    pages: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class PinnedFile:
    """One file of the snapshot with its pinned size and hash.

    `document` is what an Evaluation Case names it by, `source_path` its
    path in the repository, and `local_path` its path in the snapshot folder.
    """

    document: str
    source_path: str
    local_path: str
    sha256: str
    size_bytes: int


@dataclass(frozen=True, slots=True)
class Manifest:
    """The pinned snapshot: where it comes from and every file in it."""

    corpus: str
    repository: str
    commit: str
    license: LicenseTerms
    license_file: PinnedFile
    documents: tuple[PinnedFile, ...]

    @property
    def files(self) -> tuple[PinnedFile, ...]:
        return (self.license_file, *self.documents)

    def url(self, pinned: PinnedFile) -> str:
        """The raw download address of one file at the pinned commit."""
        return raw_url(self.repository, self.commit, pinned.source_path)


@dataclass(frozen=True, slots=True)
class FetchReport:
    """How many files one fetch downloaded and how many it kept as they were."""

    downloaded: int
    reused: int


def raw_url(repository: str, commit: str, source_path: str) -> str:
    match = _REPOSITORY.fullmatch(repository)
    if match is None:
        raise InvalidPublicCorpus(
            "repository must be https://github.com/<owner>/<name>"
        )
    owner, name = match.groups()
    return f"https://raw.githubusercontent.com/{owner}/{name}/{commit}/{source_path}"


def page_file(language: str, page: str) -> tuple[str, str, str]:
    """A page's Document ID, repository path, and snapshot path."""
    return (
        f"{DOCUMENT_PREFIX}/{language}/{page}",
        f"content/{language}/docs/{page}",
        f"{language}/{page}",
    )


def load_selection(path: Path) -> Selection:
    """Read and check the selection a person wrote."""
    fields = _object(_read_json(path, "the selection"), "the selection")
    pages = fields.get("pages")
    if not isinstance(pages, list) or not pages:
        raise InvalidPublicCorpus("the selection needs a non-empty list of pages")
    chosen: list[str] = []
    for page in pages:  # pyright: ignore[reportUnknownVariableType]
        if not isinstance(page, str) or not _PAGE.fullmatch(page):
            raise InvalidPublicCorpus(
                "every page must be a lowercase path ending in .md"
            )
        chosen.append(page)
    if len(set(chosen)) != len(chosen):
        raise InvalidPublicCorpus("a page is selected twice")
    if len(chosen) * len(LANGUAGES) > MAX_DOCUMENTS:
        raise InvalidPublicCorpus(f"the selection is over {MAX_DOCUMENTS} Documents")
    return Selection(
        corpus=_corpus(fields.get("corpus")),
        repository=_repository(fields.get("repository")),
        commit=_commit(fields.get("commit")),
        license=_license(fields.get("license")),
        pages=tuple(sorted(chosen)),
    )


async def build_manifest(
    selection: Selection, client: httpx.AsyncClient
) -> dict[str, Any]:
    """Download every selected file once and record its size and hash.

    Run on purpose, when a person changes the selection; the result is
    reviewed and committed like code.
    """
    license_path = selection.license.file
    license_bytes = await _download(
        client,
        raw_url(selection.repository, selection.commit, license_path),
        limit=MAX_FILE_BYTES,
        document=license_path,
        pinned=False,
    )
    documents: list[dict[str, Any]] = []
    for page in selection.pages:
        for language in LANGUAGES:
            document, source_path, _ = page_file(language, page)
            content = await _download(
                client,
                raw_url(selection.repository, selection.commit, source_path),
                limit=MAX_FILE_BYTES,
                document=document,
                pinned=False,
            )
            documents.append(
                {
                    "document": document,
                    "language": language,
                    "page": page,
                    "license": selection.license.license_id,
                    "sha256": _sha256(content),
                    "size_bytes": len(content),
                }
            )
    return {
        "manifest_version": MANIFEST_VERSION,
        "corpus": selection.corpus,
        "repository": selection.repository,
        "commit": selection.commit,
        "licenses": [
            {
                "license": selection.license.license_id,
                "file": license_path,
                "attribution": selection.license.attribution,
                "sha256": _sha256(license_bytes),
                "size_bytes": len(license_bytes),
            }
        ],
        "documents": sorted(documents, key=lambda entry: entry["document"]),
    }


def manifest_text(manifest: Mapping[str, Any]) -> str:
    """The manifest's one canonical spelling: sorted keys, ASCII, one newline."""
    return json.dumps(manifest, ensure_ascii=True, indent=2, sort_keys=True) + "\n"


def load_manifest(path: Path) -> Manifest:
    """Read and check the committed manifest.

    Every value that becomes a URL or a file path is checked here, before
    any download or write: the manifest decides where bytes go.
    """
    fields = _object(_read_json(path, "the manifest"), "the manifest")
    version = fields.get("manifest_version")
    if type(version) is not int or version != MANIFEST_VERSION:
        raise InvalidPublicCorpus("the manifest's version is not supported")
    licenses = fields.get("licenses")
    if not isinstance(licenses, list) or len(licenses) != 1:  # pyright: ignore[reportUnknownArgumentType]
        raise InvalidPublicCorpus("the manifest must list exactly one license")
    entry = _object(licenses[0], "the license entry")  # pyright: ignore[reportUnknownArgumentType]
    terms = _license(
        {key: entry.get(key) for key in ("license", "file", "attribution")}
    )
    license_file = PinnedFile(
        document=terms.file,
        source_path=terms.file,
        local_path=terms.file,
        sha256=_hash(entry.get("sha256"), terms.file),
        size_bytes=_size(entry.get("size_bytes"), terms.file),
    )
    items = fields.get("documents")
    if not isinstance(items, list) or not items:
        raise InvalidPublicCorpus("the manifest needs a non-empty list of documents")
    if len(items) > MAX_DOCUMENTS:  # pyright: ignore[reportUnknownArgumentType]
        raise InvalidPublicCorpus(f"the manifest is over {MAX_DOCUMENTS} Documents")
    documents: list[PinnedFile] = []
    for item in items:  # pyright: ignore[reportUnknownVariableType]
        documents.append(_pinned_document(_object(item, "a document entry"), terms))  # pyright: ignore[reportUnknownArgumentType]
    names = [pinned.document for pinned in documents]
    if len(set(names)) != len(names):
        raise InvalidPublicCorpus("a Document is listed twice")
    return Manifest(
        corpus=_corpus(fields.get("corpus")),
        repository=_repository(fields.get("repository")),
        commit=_commit(fields.get("commit")),
        license=terms,
        license_file=license_file,
        documents=tuple(sorted(documents, key=lambda pinned: pinned.document)),
    )


def _pinned_document(entry: Mapping[str, Any], terms: LicenseTerms) -> PinnedFile:
    document = entry.get("document")
    name = (
        document if isinstance(document, str) and document.isascii() else "a document"
    )
    language, page = entry.get("language"), entry.get("page")
    if language not in LANGUAGES:
        raise InvalidPublicCorpus(
            f"{name}: language must be one of {', '.join(LANGUAGES)}"
        )
    if not isinstance(page, str) or not _PAGE.fullmatch(page):
        raise InvalidPublicCorpus(
            f"{name}: page must be a lowercase path ending in .md"
        )
    expected, source_path, local_path = page_file(str(language), page)
    if document != expected:
        raise InvalidPublicCorpus(f"{name}: document must be {expected}")
    if entry.get("license") != terms.license_id:
        raise InvalidPublicCorpus(f"{expected}: names no license of the inventory")
    return PinnedFile(
        document=expected,
        source_path=source_path,
        local_path=local_path,
        sha256=_hash(entry.get("sha256"), expected),
        size_bytes=_size(entry.get("size_bytes"), expected),
    )


async def fetch_snapshot(
    manifest: Manifest, target: Path, client: httpx.AsyncClient
) -> FetchReport:
    """Make `target` hold exactly the pinned files, downloading what is missing.

    Refuses a folder that holds a file the manifest does not list before any
    download. A file already matching is kept; any other is downloaded and
    replaced only when the download matches. Ends with `check_snapshot`.
    """
    _prepare(manifest, target)
    downloaded = reused = 0
    for pinned in manifest.files:
        local = target / pinned.local_path
        if _matches(local, pinned):
            reused += 1
            continue
        content = await _download(
            client,
            manifest.url(pinned),
            limit=pinned.size_bytes,
            document=pinned.document,
            pinned=True,
        )
        if len(content) != pinned.size_bytes or _sha256(content) != pinned.sha256:
            raise ChangedFile(pinned.document, "the download differs from the manifest")
        _write(target, pinned.local_path, content)
        downloaded += 1
    _write(target, ATTRIBUTION_FILE, attribution_text(manifest).encode())
    check_snapshot(manifest, target)
    return FetchReport(downloaded=downloaded, reused=reused)


def _prepare(manifest: Manifest, target: Path) -> None:
    """Create the folder, drop a partial file, and refuse unlisted files."""
    if target.is_symlink():
        raise InvalidPublicCorpus("the snapshot folder must not be a symbolic link")
    partial = target / PARTIAL_FILE
    try:
        target.mkdir(parents=True, exist_ok=True)
        if partial.is_dir() and not partial.is_symlink():
            raise InvalidPublicCorpus(f"{PARTIAL_FILE} is a folder")
        partial.unlink(missing_ok=True)
    except OSError:
        raise InvalidPublicCorpus("the snapshot folder cannot be prepared") from None
    _refuse_unexpected(manifest, target)


def check_snapshot(manifest: Manifest, target: Path) -> None:
    """Raise unless `target` holds exactly the pinned files and the attribution."""
    if target.is_symlink() or not target.is_dir():
        raise InvalidPublicCorpus("the snapshot folder does not exist")
    _refuse_unexpected(manifest, target)
    for pinned in manifest.files:
        local = target / pinned.local_path
        if not local.exists() and not local.is_symlink():
            raise MissingFile(pinned.document, "not in the snapshot folder")
        if not _matches(local, pinned):
            raise ChangedFile(pinned.document, "differs from the manifest")
    attribution = target / ATTRIBUTION_FILE
    if not attribution.exists() and not attribution.is_symlink():
        raise MissingFile(ATTRIBUTION_FILE, "not in the snapshot folder")
    if _bytes(attribution) != attribution_text(manifest).encode():
        raise ChangedFile(ATTRIBUTION_FILE, "differs from the manifest")


def attribution_text(manifest: Manifest) -> str:
    """The credit the license asks for, with the exact source of every file."""
    lines = [
        f"# {manifest.corpus}",
        "",
        manifest.license.attribution,
        "",
        f"- License: {manifest.license.license_id},"
        f" full text in `{manifest.license.file}`",
        f"- Source: {manifest.repository} at commit {manifest.commit}",
        "- Changes: none; every file is the exact bytes of that commit",
        "",
        "## Files",
        "",
    ]
    lines += [
        f"- `{pinned.local_path}` from `{pinned.source_path}`"
        for pinned in manifest.documents
    ]
    return "\n".join(lines) + "\n"


def _refuse_unexpected(manifest: Manifest, target: Path) -> None:
    allowed = {pinned.local_path for pinned in manifest.files} | {ATTRIBUTION_FILE}
    for name in sorted(_listed(target)):
        if name not in allowed:
            shown = name if name.isascii() else "a file with a non-ASCII name"
            raise UnexpectedFile(shown, "is not listed by the manifest")


def _listed(target: Path) -> Iterator[str]:
    """Every entry under `target` that is not a real folder, as a relative path.

    A folder that cannot be read raises instead of being skipped, so a file
    hidden inside it cannot pass the check.
    """

    def refuse(error: OSError) -> None:
        raise InvalidPublicCorpus("a folder of the snapshot cannot be listed") from None

    for folder, subfolders, files in target.walk(on_error=refuse):
        for name in subfolders:
            if (folder / name).is_symlink():
                yield (folder / name).relative_to(target).as_posix()
        for name in files:
            yield (folder / name).relative_to(target).as_posix()


def _matches(local: Path, pinned: PinnedFile) -> bool:
    """True when `local` is a regular file with exactly the pinned bytes."""
    content = _bytes(local)
    return (
        content is not None
        and len(content) == pinned.size_bytes
        and _sha256(content) == pinned.sha256
    )


def _bytes(local: Path) -> bytes | None:
    """A regular file's bytes, or None for a link, a folder, or an unreadable file."""
    try:
        if local.is_symlink() or not local.is_file():
            return None
        if local.stat().st_size > MAX_FILE_BYTES:
            return None
        return local.read_bytes()
    except OSError:
        return None


async def _download(
    client: httpx.AsyncClient, url: str, *, limit: int, document: str, pinned: bool
) -> bytes:
    """The body of one GET, refused past `limit` bytes.

    No redirect is followed and no compressed body accepted, so the bytes
    read are the bytes sent, and a small reply cannot expand into a large one.
    """
    body = bytearray()
    try:
        async with (
            asyncio.timeout(REQUEST_DEADLINE_SECONDS),
            client.stream(
                "GET",
                url,
                headers={"Accept-Encoding": "identity"},
                timeout=REQUEST_TIMEOUT,
                follow_redirects=False,
            ) as response,
        ):
            if response.status_code != 200:
                raise FetchFailed(document, f"HTTP status {response.status_code}")
            if response.headers.get("content-encoding", "identity") != "identity":
                raise FetchFailed(document, "the reply is compressed")
            async for piece in response.aiter_bytes():
                body += piece
                if len(body) > limit:
                    if pinned:
                        raise ChangedFile(document, "is larger than the manifest says")
                    raise FetchFailed(document, f"is over {limit} bytes")
    except httpx.HTTPError as error:
        raise FetchFailed(document, type(error).__name__) from None
    except TimeoutError:
        raise FetchFailed(document, "took longer than the deadline") from None
    if not body:
        raise FetchFailed(document, "is empty")
    return bytes(body)


def _write(target: Path, name: str, content: bytes) -> None:
    """Write `content` to `target/name` so the name only ever holds all of it."""
    partial = target / PARTIAL_FILE
    final = target / name
    try:
        final.parent.mkdir(parents=True, exist_ok=True)
        if final.is_symlink():
            final.unlink()
        partial.write_bytes(content)
        partial.replace(final)
    except OSError:
        with contextlib.suppress(OSError):
            partial.unlink(missing_ok=True)
        raise InvalidPublicCorpus(f"{name} cannot be written") from None


def _read_json(path: Path, name: str) -> object:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError, ValueError, RecursionError:
        raise InvalidPublicCorpus(f"{name} cannot be read as JSON") from None


def _object(value: object, name: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise InvalidPublicCorpus(f"{name} must be an object")
    return value  # pyright: ignore[reportUnknownVariableType]


def _corpus(value: object) -> str:
    if not isinstance(value, str) or not _CORPUS.fullmatch(value):
        raise InvalidPublicCorpus("corpus must be lowercase words joined by hyphens")
    return value


def _repository(value: object) -> str:
    if not isinstance(value, str) or not _REPOSITORY.fullmatch(value):
        raise InvalidPublicCorpus(
            "repository must be https://github.com/<owner>/<name>"
        )
    return value


def _commit(value: object) -> str:
    if not isinstance(value, str) or not _COMMIT.fullmatch(value):
        raise InvalidPublicCorpus("commit must be a full 40-character commit hash")
    return value


def _license(value: object) -> LicenseTerms:
    fields = _object(value, "the license")
    license_id, file, attribution = (
        fields.get("license"),
        fields.get("file"),
        fields.get("attribution"),
    )
    if not isinstance(license_id, str) or license_id not in APPROVED_LICENSES:
        raise UnapprovedLicense("the license is not on the approved list")
    if not isinstance(file, str) or not _LICENSE_FILE.fullmatch(file):
        raise InvalidPublicCorpus("the license file must be a top-level file name")
    # Compared ignoring case: macOS treats `en` and `EN` as one name.
    if file.casefold() in {name.casefold() for name in _RESERVED}:
        raise InvalidPublicCorpus("the license file name is reserved")
    # `isprintable` is False for line breaks, control characters, and lone
    # surrogates, which UTF-8 cannot hold.
    if (
        not isinstance(attribution, str)
        or not attribution.strip()
        or not attribution.isprintable()
        or len(attribution) > MAX_ATTRIBUTION_CHARACTERS
    ):
        raise InvalidPublicCorpus("the attribution must be one line of printable text")
    return LicenseTerms(license_id=license_id, file=file, attribution=attribution)


def _hash(value: object, document: str) -> str:
    if not isinstance(value, str) or not _SHA256.fullmatch(value):
        raise InvalidPublicCorpus(f"{document}: sha256 must be 64 lowercase hex digits")
    return value


def _size(value: object, document: str) -> int:
    if type(value) is not int or not 0 < value <= MAX_FILE_BYTES:
        raise InvalidPublicCorpus(
            f"{document}: size_bytes must be 1 to {MAX_FILE_BYTES}"
        )
    return value


def _sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()
```

Кілька рядків, які варто зрозуміти:

- `load_manifest` ще раз перевіряє `page`, `language` і `document`, хоча їх записав `build_manifest`. Маніфест — закомічений файл, який будь-хто може змінити в pull request, і саме він вирішує, яку URL викликати і куди писати байти.
- Правило атрибуції в `_license` використовує `isprintable()`: одна перевірка відхиляє переноси рядків, табуляції, керівні символи та одиночні сурогати, тож атрибуція ніколи не зламає `ATTRIBUTION.md`.
- `_size` використовує `type(value) is not int`, а не `isinstance`. У Python `True` — це `int`, тож `isinstance(True, int)` істинне, і `"size_bytes": true` пройшло б як 1.
- `_prepare` і `_write` — звичайні функції, які викликає асинхронний код. Файли малі, а команда працює сама, тож коротке блокування циклу подій тут нічому не шкодить.
- `_download` викликається з `pinned=False` під час побудови маніфесту, де годиться будь-який розмір до `MAX_FILE_BYTES`, і з `pinned=True` під час завантаження, де один зайвий байт означає, що файл змінився.

**Перевірка.** `uv run pyright src/knowledge_service/evaluation_public_corpus.py` показує 0 помилок.

## Крок 4 — Протестувати модуль

**Крок із програмуванням.**

**Простими словами.** Ці тести запускають модуль проти підробленого GitHub, що живе в пам'яті, тож їм не потрібна мережа і вони завжди дають однаковий результат. Вони показують, що правильні файли закріплено обома мовами, що друге завантаження нічого не завантажує і що кожен вид поганої відповіді чи поганого файлу дає типізовану помилку з назвою файлу. Ще один тест, вимкнений за замовчуванням, справді завантажує закомічений маніфест з GitHub.

Що покривають тести:

| Група | Тести |
|---|---|
| Вибір | сторінки відсортовано; несхвалена ліцензія; шляхи поза документацією; короткий коміт, чужий хост, дублікат, забагато, порожньо; атрибуція, що не є одним друкованим рядком; файл ліцензії з назвою як у запису знімка, у будь-якому регістрі; глибоко вкладений JSON |
| Маніфест | обидві мови закріплено з правильними хешами; той самий текст двічі; відсутню сторінку названо; зламані записи відхилено; інша версія; порожня сторінка; закомічений маніфест узгоджений із закоміченим вибором |
| Завантаження | повне відтворення з атрибуцією; друге завантаження не робить запитів; запитується лише закріплений коміт |
| Відмови | змінений файл (того самого розміру, коротший, довший) не записано; нескінченне тіло зупиняється на межі; 404, 500, переспрямування, стиснена відповідь; тайм-аут; тіло, що сочиться, зупиняється на дедлайні; перерване завантаження продовжується; залишений `.partial` прибрано |
| Стан теки | змінений чи непрочитний файл завантажено знову; символьне посилання замінено, його ціль не зачеплено; зайвий файл відхилено до будь-якого запиту; тека `.partial` і ціль-файл відхилені; файл у непрочитній теці не проходить; відсутній файл названо |
| Тиша | маркер, підкладений у сторінку, ніколи не з'являється в помилці |
| Наживо | закомічений маніфест відтворюється з GitHub (`-m live`) |

Підроблений сервер — це `Server`: словник від шляху в репозиторії до байтів, який обслуговує `httpx.MockTransport`. Він записує кожну запитану URL, тож тест може довести «жодного запиту». Його хук `respond` замінює відповідь для тестів відмов.

Створіть `tests/test_evaluation_public_corpus.py`:

```python
"""Tests for the public Kubernetes evaluation corpus (M10-T03).

The repository here is a dictionary served by `httpx.MockTransport`; no test
calls the network except the one marked `live`.
"""

import asyncio
import hashlib
import json
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

import httpx
import pytest

from knowledge_service import evaluation_public_corpus
from knowledge_service.evaluation_public_corpus import (
    ATTRIBUTION_FILE,
    MAX_DOCUMENTS,
    PARTIAL_FILE,
    ChangedFile,
    FetchFailed,
    InvalidPublicCorpus,
    Manifest,
    MissingFile,
    UnapprovedLicense,
    UnexpectedFile,
    build_manifest,
    check_snapshot,
    fetch_snapshot,
    load_manifest,
    load_selection,
    manifest_text,
)

ROOT = Path(__file__).resolve().parents[1]
COMMIT = "0123456789abcdef0123456789abcdef01234567"
BASE = f"https://raw.githubusercontent.com/kubernetes/website/{COMMIT}/"
SELECTION: dict[str, Any] = {
    "corpus": "kubernetes-docs-en-uk",
    "repository": "https://github.com/kubernetes/website",
    "commit": COMMIT,
    "license": {
        "license": "CC-BY-4.0",
        "file": "LICENSE",
        "attribution": "Kubernetes Documentation by The Kubernetes Authors, CC BY 4.0.",
    },
    "pages": [
        "concepts/workloads/pods/init-containers.md",
        "concepts/overview/components.md",
    ],
}
MARKER = "MARKER-PAGE-TEXT-7f3a"


def _repository() -> dict[str, bytes]:
    return {
        "LICENSE": b"Attribution 4.0 International\n",
        "content/en/docs/concepts/overview/components.md": b"# Components\n",
        "content/uk/docs/concepts/overview/components.md": "# Компоненти\n".encode(),
        "content/en/docs/concepts/workloads/pods/init-containers.md": (
            f"# Init containers\n{MARKER}\n".encode()
        ),
        "content/uk/docs/concepts/workloads/pods/init-containers.md": (
            "# Init-контейнери\n".encode()
        ),
    }


class Server:
    """A fake raw.githubusercontent.com that records every request."""

    def __init__(self, files: dict[str, bytes]) -> None:
        self.files = files
        self.requests: list[str] = []
        self.respond: Callable[[str], httpx.Response] | None = None

    def handle(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.requests.append(url)
        assert request.headers["accept-encoding"] == "identity"
        if self.respond is not None:
            return self.respond(url)
        if not url.startswith(BASE) or url[len(BASE) :] not in self.files:
            return httpx.Response(404)
        return httpx.Response(200, content=self.files[url[len(BASE) :]])

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self.handle))


def _write_json(path: Path, value: object) -> Path:
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


async def _manifest(tmp_path: Path, server: Server) -> Manifest:
    selection = load_selection(_write_json(tmp_path / "selection.json", SELECTION))
    async with server.client() as client:
        manifest = await build_manifest(selection, client)
    path = tmp_path / "manifest.json"
    path.write_text(manifest_text(manifest), encoding="utf-8")
    server.requests.clear()
    return load_manifest(path)


async def _fetch(manifest: Manifest, target: Path, server: Server) -> tuple[int, int]:
    async with server.client() as client:
        report = await fetch_snapshot(manifest, target, client)
    return report.downloaded, report.reused


# --- selection -------------------------------------------------------------


def test_selection_is_read_and_pages_sorted(tmp_path: Path) -> None:
    selection = load_selection(_write_json(tmp_path / "s.json", SELECTION))

    assert selection.pages == (
        "concepts/overview/components.md",
        "concepts/workloads/pods/init-containers.md",
    )
    assert selection.license.license_id == "CC-BY-4.0"


def test_selection_refuses_an_unapproved_license(tmp_path: Path) -> None:
    selection = {
        **SELECTION,
        "license": {**SELECTION["license"], "license": "CC-BY-NC-4.0"},
    }

    with pytest.raises(UnapprovedLicense):
        load_selection(_write_json(tmp_path / "s.json", selection))


@pytest.mark.parametrize(
    "page",
    [
        "../../../LICENSE.md",
        "concepts/../secret.md",
        "/etc/passwd.md",
        "images/logo.png",
        "concepts/Pods.md",
        "concepts/pods.md\n",
        "",
    ],
)
def test_selection_refuses_a_page_outside_the_docs(tmp_path: Path, page: str) -> None:
    selection = {**SELECTION, "pages": [page]}

    with pytest.raises(InvalidPublicCorpus, match="lowercase path"):
        load_selection(_write_json(tmp_path / "s.json", selection))


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"commit": "main"}, "40-character"),
        ({"repository": "https://example.com/kubernetes/website"}, "github.com"),
        ({"pages": ["concepts/a.md", "concepts/a.md"]}, "twice"),
        ({"pages": [f"p{n}.md" for n in range(MAX_DOCUMENTS)]}, "over"),
        ({"pages": []}, "non-empty"),
    ],
)
def test_selection_refuses_a_broken_rule(
    tmp_path: Path, change: dict[str, Any], message: str
) -> None:
    with pytest.raises(InvalidPublicCorpus, match=message):
        load_selection(_write_json(tmp_path / "s.json", {**SELECTION, **change}))


@pytest.mark.parametrize(
    "attribution",
    ["Credit \ud800", "Credit\r# injected heading", "Credit\tTab", "x" * 301, "  "],
)
def test_selection_refuses_an_attribution_that_is_not_one_printable_line(
    tmp_path: Path, attribution: str
) -> None:
    selection = {
        **SELECTION,
        "license": {**SELECTION["license"], "attribution": attribution},
    }

    with pytest.raises(InvalidPublicCorpus, match="printable"):
        load_selection(_write_json(tmp_path / "s.json", selection))


@pytest.mark.parametrize(
    "file", ["attribution.md", "ATTRIBUTION.md", "EN", "Uk", ".partial"]
)
def test_selection_refuses_a_license_file_named_like_a_snapshot_entry(
    tmp_path: Path, file: str
) -> None:
    selection = {**SELECTION, "license": {**SELECTION["license"], "file": file}}

    with pytest.raises(InvalidPublicCorpus):
        load_selection(_write_json(tmp_path / "s.json", selection))


def test_deeply_nested_json_is_a_typed_refusal(tmp_path: Path) -> None:
    path = tmp_path / "deep.json"
    path.write_text("[" * 300_000 + "]" * 300_000, encoding="utf-8")

    with pytest.raises(InvalidPublicCorpus, match="JSON"):
        load_manifest(path)
    with pytest.raises(InvalidPublicCorpus, match="JSON"):
        load_selection(path)


# --- manifest --------------------------------------------------------------


async def test_manifest_pins_every_page_in_both_languages(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)

    assert [pinned.document for pinned in manifest.documents] == [
        "kubernetes/en/concepts/overview/components.md",
        "kubernetes/en/concepts/workloads/pods/init-containers.md",
        "kubernetes/uk/concepts/overview/components.md",
        "kubernetes/uk/concepts/workloads/pods/init-containers.md",
    ]
    content = _repository()["content/uk/docs/concepts/overview/components.md"]
    uk = manifest.documents[2]
    assert uk.sha256 == hashlib.sha256(content).hexdigest()
    assert uk.size_bytes == len(content)
    assert (
        manifest.license_file.sha256
        == hashlib.sha256(b"Attribution 4.0 International\n").hexdigest()
    )


async def test_manifest_text_is_the_same_for_the_same_repository(
    tmp_path: Path,
) -> None:
    selection = load_selection(_write_json(tmp_path / "s.json", SELECTION))
    texts: list[str] = []
    for _ in range(2):
        async with Server(_repository()).client() as client:
            texts.append(manifest_text(await build_manifest(selection, client)))

    assert texts[0] == texts[1]
    assert texts[0].isascii()
    assert MARKER not in texts[0]


async def test_building_a_manifest_refuses_a_missing_page(tmp_path: Path) -> None:
    files = _repository()
    del files["content/uk/docs/concepts/overview/components.md"]
    selection = load_selection(_write_json(tmp_path / "s.json", SELECTION))

    async with Server(files).client() as client:
        with pytest.raises(FetchFailed) as caught:
            await build_manifest(selection, client)

    assert caught.value.document == "kubernetes/uk/concepts/overview/components.md"
    assert "404" in str(caught.value)


def _entry_change(manifest: dict[str, Any], key: str, value: object) -> dict[str, Any]:
    first = {**manifest["documents"][0], key: value}
    return {**manifest, "documents": [first, *manifest["documents"][1:]]}


@pytest.mark.parametrize(
    ("key", "value", "message"),
    [
        ("page", "../../../../etc/passwd.md", "lowercase path"),
        ("language", "ru", "language"),
        ("document", "kubernetes/en/other.md", "document must be"),
        ("license", "MIT", "no license of the inventory"),
        ("sha256", "ABC", "sha256"),
        ("size_bytes", True, "size_bytes"),
        ("size_bytes", 0, "size_bytes"),
    ],
)
async def test_manifest_refuses_an_entry_that_breaks_a_rule(
    tmp_path: Path, key: str, value: object, message: str
) -> None:
    await _manifest(tmp_path, Server(_repository()))
    recorded = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))

    with pytest.raises(InvalidPublicCorpus, match=message):
        load_manifest(
            _write_json(tmp_path / "bad.json", _entry_change(recorded, key, value))
        )


async def test_manifest_refuses_an_unapproved_license(tmp_path: Path) -> None:
    await _manifest(tmp_path, Server(_repository()))
    recorded = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    recorded["licenses"][0]["license"] = "CC-BY-SA-4.0"

    with pytest.raises(UnapprovedLicense):
        load_manifest(_write_json(tmp_path / "bad.json", recorded))


@pytest.mark.parametrize("version", [True, 1.0, "1", 2])
async def test_manifest_refuses_another_version(
    tmp_path: Path, version: object
) -> None:
    await _manifest(tmp_path, Server(_repository()))
    recorded = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))

    with pytest.raises(InvalidPublicCorpus, match="version"):
        load_manifest(
            _write_json(
                tmp_path / "bad.json", {**recorded, "manifest_version": version}
            )
        )


async def test_building_a_manifest_refuses_an_empty_page(tmp_path: Path) -> None:
    files = _repository()
    files["content/uk/docs/concepts/overview/components.md"] = b""
    selection = load_selection(_write_json(tmp_path / "s.json", SELECTION))

    async with Server(files).client() as client:
        with pytest.raises(FetchFailed, match="empty"):
            await build_manifest(selection, client)


def test_committed_manifest_matches_the_committed_selection() -> None:
    folder = ROOT / "datasets/public-corpus"
    selection = load_selection(folder / "selection.json")
    manifest = load_manifest(folder / "manifest.json")

    assert (manifest.corpus, manifest.repository, manifest.commit) == (
        selection.corpus,
        selection.repository,
        selection.commit,
    )
    assert manifest.license == selection.license
    assert sorted(pinned.document for pinned in manifest.documents) == sorted(
        f"kubernetes/{language}/{page}"
        for page in selection.pages
        for language in ("en", "uk")
    )
    text = (folder / "manifest.json").read_text(encoding="utf-8")
    assert manifest_text(json.loads(text)) == text


# --- fetch -----------------------------------------------------------------


async def test_fetch_rebuilds_the_snapshot_and_its_attribution(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    target = tmp_path / "snapshot"

    assert await _fetch(manifest, target, server) == (5, 0)

    assert (
        target / "uk/concepts/overview/components.md"
    ).read_bytes() == _repository()["content/uk/docs/concepts/overview/components.md"]
    assert (target / "LICENSE").read_bytes() == b"Attribution 4.0 International\n"
    attribution = (target / ATTRIBUTION_FILE).read_text(encoding="utf-8")
    assert COMMIT in attribution
    assert "CC-BY-4.0" in attribution
    assert "`uk/concepts/overview/components.md`" in attribution
    check_snapshot(manifest, target)


async def test_a_second_fetch_downloads_nothing(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    target = tmp_path / "snapshot"
    await _fetch(manifest, target, server)
    server.requests.clear()

    assert await _fetch(manifest, target, server) == (0, 5)
    assert server.requests == []


async def test_fetch_asks_only_for_the_pinned_commit(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    await _fetch(manifest, tmp_path / "snapshot", server)

    assert len(server.requests) == 5
    assert all(url.startswith(BASE) for url in server.requests)


# One letter swapped for another of the same size, one letter dropped, one added.
@pytest.mark.parametrize(
    "changed", ["# Компонента\n", "# Компонент\n", "# Компоненти!\n"]
)
async def test_a_changed_upstream_file_is_refused_and_not_written(
    tmp_path: Path, changed: str
) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    page = "content/uk/docs/concepts/overview/components.md"
    server.files[page] = changed.encode()
    target = tmp_path / "snapshot"

    with pytest.raises(ChangedFile) as caught:
        await _fetch(manifest, target, server)

    assert caught.value.document == "kubernetes/uk/concepts/overview/components.md"
    assert not (target / "uk/concepts/overview/components.md").exists()
    assert not (target / PARTIAL_FILE).exists()
    assert not (target / ATTRIBUTION_FILE).exists()


async def test_a_body_longer_than_pinned_stops_reading(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    sent = 0

    async def endless() -> AsyncIterator[bytes]:
        nonlocal sent
        while True:
            sent += 1024
            yield b"x" * 1024

    server.respond = lambda url: httpx.Response(200, content=endless())

    with pytest.raises(ChangedFile, match="larger"):
        await _fetch(manifest, tmp_path / "snapshot", server)

    assert sent <= manifest.license_file.size_bytes + 1024


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(404),
        httpx.Response(500),
        httpx.Response(301, headers={"location": "https://example.com/LICENSE"}),
        httpx.Response(200, content=b"x", headers={"content-encoding": "gzip"}),
    ],
)
async def test_fetch_refuses_a_reply_that_is_not_the_file(
    tmp_path: Path, response: httpx.Response
) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    server.respond = lambda url: response

    with pytest.raises(FetchFailed) as caught:
        await _fetch(manifest, tmp_path / "snapshot", server)

    assert caught.value.document == "LICENSE"
    assert len(server.requests) == 1


async def test_a_timeout_is_a_typed_failure(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)

    def time_out(url: str) -> httpx.Response:
        raise httpx.ReadTimeout("slow")

    server.respond = time_out

    with pytest.raises(FetchFailed, match="ReadTimeout"):
        await _fetch(manifest, tmp_path / "snapshot", server)


async def test_a_trickling_download_stops_at_the_deadline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    monkeypatch.setattr(evaluation_public_corpus, "REQUEST_DEADLINE_SECONDS", 0.2)

    async def trickle() -> AsyncIterator[bytes]:
        while True:
            await asyncio.sleep(0.05)
            yield b""

    server.respond = lambda url: httpx.Response(200, content=trickle())

    with pytest.raises(FetchFailed, match="deadline"):
        await _fetch(manifest, tmp_path / "snapshot", server)


async def test_an_interrupted_fetch_resumes_where_it_stopped(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    target = tmp_path / "snapshot"
    broken = BASE + "content/en/docs/concepts/workloads/pods/init-containers.md"
    server.respond = lambda url: (
        httpx.Response(503)
        if url == broken
        else httpx.Response(200, content=server.files[url[len(BASE) :]])
    )
    with pytest.raises(FetchFailed):
        await _fetch(manifest, target, server)
    assert not (target / PARTIAL_FILE).exists()
    server.respond = None
    server.requests.clear()

    assert await _fetch(manifest, target, server) == (3, 2)
    check_snapshot(manifest, target)


async def test_a_leftover_partial_file_is_removed(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    target = tmp_path / "snapshot"
    target.mkdir()
    (target / PARTIAL_FILE).write_bytes(b"half a page")

    await _fetch(manifest, target, server)

    assert not (target / PARTIAL_FILE).exists()


async def test_an_edited_local_file_is_downloaded_again(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    target = tmp_path / "snapshot"
    await _fetch(manifest, target, server)
    local = target / "en/concepts/overview/components.md"
    local.write_bytes(b"# Edited by hand\n")

    with pytest.raises(ChangedFile):
        check_snapshot(manifest, target)
    assert await _fetch(manifest, target, server) == (1, 4)
    assert local.read_bytes() == b"# Components\n"


async def test_a_symbolic_link_is_replaced_and_its_target_untouched(
    tmp_path: Path,
) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    target = tmp_path / "snapshot"
    await _fetch(manifest, target, server)
    outside = tmp_path / "outside.md"
    outside.write_bytes(b"# Components\n")
    local = target / "en/concepts/overview/components.md"
    local.unlink()
    local.symlink_to(outside)

    with pytest.raises(ChangedFile):
        check_snapshot(manifest, target)
    await _fetch(manifest, target, server)

    assert not local.is_symlink()
    assert outside.read_bytes() == b"# Components\n"


async def test_an_unlisted_file_is_refused_before_any_download(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    target = tmp_path / "snapshot"
    (target / "en").mkdir(parents=True)
    (target / "en/notes.md").write_text("mine", encoding="utf-8")

    with pytest.raises(UnexpectedFile) as caught:
        await _fetch(manifest, target, server)

    assert caught.value.document == "en/notes.md"
    assert server.requests == []


async def test_a_partial_folder_is_a_typed_refusal(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    target = tmp_path / "snapshot"
    (target / PARTIAL_FILE).mkdir(parents=True)

    with pytest.raises(InvalidPublicCorpus, match="folder"):
        await _fetch(manifest, target, server)
    assert server.requests == []


async def test_a_target_that_is_a_file_is_a_typed_refusal(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    target = tmp_path / "snapshot"
    target.write_text("not a folder", encoding="utf-8")

    with pytest.raises(InvalidPublicCorpus):
        await _fetch(manifest, target, server)


async def test_an_unreadable_file_is_downloaded_again(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    target = tmp_path / "snapshot"
    await _fetch(manifest, target, server)
    local = target / "en/concepts/overview/components.md"
    local.chmod(0)

    with pytest.raises(ChangedFile):
        check_snapshot(manifest, target)
    assert await _fetch(manifest, target, server) == (1, 4)
    assert local.read_bytes() == b"# Components\n"


async def test_a_file_in_an_unreadable_folder_cannot_pass(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    target = tmp_path / "snapshot"
    await _fetch(manifest, target, server)
    hidden = target / "en/hidden"
    hidden.mkdir()
    (hidden / "notes.md").write_text("mine", encoding="utf-8")
    hidden.chmod(0)
    try:
        with pytest.raises(InvalidPublicCorpus, match="listed"):
            check_snapshot(manifest, target)
    finally:
        hidden.chmod(0o700)


async def test_check_names_a_missing_file(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    target = tmp_path / "snapshot"
    await _fetch(manifest, target, server)
    (target / "uk/concepts/workloads/pods/init-containers.md").unlink()

    with pytest.raises(MissingFile) as caught:
        check_snapshot(manifest, target)

    assert (
        caught.value.document
        == "kubernetes/uk/concepts/workloads/pods/init-containers.md"
    )


async def test_errors_never_repeat_page_text(tmp_path: Path) -> None:
    server = Server(_repository())
    manifest = await _manifest(tmp_path, server)
    page = "content/en/docs/concepts/workloads/pods/init-containers.md"
    server.files[page] = f"# Init container!\n{MARKER}\n".encode()

    with pytest.raises(ChangedFile) as caught:
        await _fetch(manifest, tmp_path / "snapshot", server)

    assert MARKER not in str(caught.value)
    assert MARKER not in repr(manifest)


@pytest.mark.live
async def test_the_committed_manifest_rebuilds_from_github(tmp_path: Path) -> None:
    manifest = load_manifest(ROOT / "datasets/public-corpus/manifest.json")

    async with httpx.AsyncClient() as client:
        report = await fetch_snapshot(manifest, tmp_path / "snapshot", client)

    assert report.downloaded == len(manifest.files)
    check_snapshot(manifest, tmp_path / "snapshot")
```

`test_committed_manifest_matches_the_committed_selection` читає справжні файли з кроків 2 і 6. Він падає, доки ви не запишете маніфест у кроці 6; так і має бути.

**Перевірка.** `uv run pytest tests/test_evaluation_public_corpus.py -q` проходить, окрім тесту закоміченого маніфесту до кроку 6.

## Крок 5 — Додати команду, цілі make і правило ігнорування

**Крок із програмуванням.**

**Простими словами.** Цей крок дає модулю команду. Одна ціль make пише маніфест з вашого вибору, інша відтворює і перевіряє теку сторінок. Теку додано до `.gitignore`, тож завантажені сторінки ніколи не потраплять у коміт випадково.

Створіть `scripts/fetch_public_corpus.py`:

```python
"""Rebuild the public Kubernetes corpus from its committed manifest.

    make public-corpus             # download what is missing, verify everything
    make public-corpus-manifest    # (re)write the manifest from the selection

The selection and the manifest live in `datasets/public-corpus/`; the files
go to the Git-ignored `datasets/external/public-corpus/`. A file is kept only
when its size and SHA-256 equal the manifest's. Each run makes at most one
request per pinned file to raw.githubusercontent.com and costs nothing.
Output is Document IDs and counts.
"""

import argparse
import asyncio
import sys
from pathlib import Path

import httpx

from knowledge_service.evaluation_public_corpus import (
    FetchFailed,
    InvalidPublicCorpus,
    build_manifest,
    fetch_snapshot,
    load_manifest,
    load_selection,
    manifest_text,
)

ROOT = Path(__file__).resolve().parents[1]
SELECTION = ROOT / "datasets/public-corpus/selection.json"
MANIFEST = ROOT / "datasets/public-corpus/manifest.json"
SNAPSHOT = ROOT / "datasets/external/public-corpus"


async def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write-manifest", action="store_true")
    arguments = parser.parse_args(argv)
    try:
        async with httpx.AsyncClient() as client:
            if arguments.write_manifest:
                manifest = await build_manifest(load_selection(SELECTION), client)
                MANIFEST.write_text(manifest_text(manifest), encoding="utf-8")
                sys.stdout.write(
                    f"manifest written: {len(manifest['documents'])} Documents\n"
                )
                return 0
            pinned = load_manifest(MANIFEST)
            report = await fetch_snapshot(pinned, SNAPSHOT, client)
    except (InvalidPublicCorpus, FetchFailed) as error:
        sys.stderr.write(f"fetch refused: {type(error).__name__}: {error}\n")
        return 1
    sys.stdout.write(
        f"snapshot verified: {len(pinned.documents)} Documents,"
        f" {report.downloaded} downloaded, {report.reused} already present\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1:])))
```

У `Makefile` додайте дві назви в рядок `.PHONY` після `eval-corpus-manifest`:

```makefile
.PHONY: ... eval-corpus eval-corpus-manifest public-corpus public-corpus-manifest api ...
```

Потім додайте цілі одразу після `eval-corpus-manifest`:

```makefile
public-corpus: ## Download the pinned public Kubernetes corpus and verify every file
	uv run python scripts/fetch_public_corpus.py

public-corpus-manifest: ## Rewrite the public corpus manifest from its selection
	uv run python scripts/fetch_public_corpus.py --write-manifest
```

Рядки рецептів починаються з табуляції, а не з пробілів. У кінець `.gitignore` додайте:

```gitignore

# Downloaded public corpora (rebuilt from committed manifests)
datasets/external/
```

**Перевірка.** `make help` (або меню) показує обидві цілі. `git check-ignore datasets/external/public-corpus/LICENSE` друкує цей шлях.

## Крок 6 — Записати маніфест, завантажити і задокументувати

**У цьому кроці без програмування**, окрім одного розділу документації.

Цей крок створює закомічений доказ, відтворює з нього знімок і фіксує дизайн.

1. Запишіть маніфест: `make public-corpus-manifest`. Очікувано: `manifest written: 44 Documents`. Це забрало близько 12 секунд.
2. Перегляньте його. `datasets/public-corpus/manifest.json` містить репозиторій, коміт, один запис ліцензії з розміром і SHA-256 її файлу та 44 записи Documents. Переконайтеся, що в ньому немає тексту сторінок.
3. Завантажте: `make public-corpus`. Очікувано: `snapshot verified: 44 Documents, 45 downloaded, 0 already present`.
4. Завантажте ще раз: очікувано `0 downloaded, 45 already present`.
5. Прочитайте `datasets/external/public-corpus/ATTRIBUTION.md`. Він називає авторів, ліцензію, коміт і кожен файл. Це перелік ліцензій, відтворений з маніфесту.
6. Доведіть відмову. Змініть один символ одного закріпленого хешу в копії маніфесту і завантажте в нову теку:

```bash
uv run python -c "
import asyncio, json, httpx
from pathlib import Path
from knowledge_service.evaluation_public_corpus import load_manifest, fetch_snapshot
data = json.loads(Path('datasets/public-corpus/manifest.json').read_text())
entry = data['documents'][0]
entry['sha256'] = ('0' if entry['sha256'][0] != '0' else '1') + entry['sha256'][1:]
Path('/tmp/edited.json').write_text(json.dumps(data))
async def main():
    async with httpx.AsyncClient() as client:
        await fetch_snapshot(load_manifest(Path('/tmp/edited.json')), Path('/tmp/edited-snapshot'), client)
asyncio.run(main())
"
rm -rf /tmp/edited.json /tmp/edited-snapshot
```

Очікувано: трасування, останній рядок якого — `knowledge_service.evaluation_public_corpus.ChangedFile: kubernetes/en/concepts/architecture/leases.md: the download differs from the manifest`.

7. Один раз запустіть живий тест: `uv run pytest tests/test_evaluation_public_corpus.py -m live -q`. Очікувано: `1 passed`.
8. Задокументуйте. У `docs/evaluation.md` замініть останнє речення розділу "Evaluation corpus", "English material comes from the public corpus of M10-T03.", цим абзацом і розділом:

```markdown
English material comes from the public corpus below.

### Public corpus

The English and Ukrainian public corpus is 22 concept pages of the Kubernetes documentation, each in both languages: 44 Documents from the `kubernetes/website` repository at one pinned commit, under CC BY 4.0. A Document is named `kubernetes/<language>/<page>`, such as `kubernetes/uk/concepts/workloads/pods/init-containers.md`; the two languages of one page share its `page`, but a Ukrainian page is a volunteer translation and may lag its English pair.

`datasets/public-corpus/selection.json` records the choice: repository, full commit hash, license, and pages. `make public-corpus-manifest` downloads each file once and writes `datasets/public-corpus/manifest.json`, which pins every file by size and SHA-256 and is the license inventory: one entry per license with its file's hash, and every Document naming its license. Only licenses on `APPROVED_LICENSES` (today `CC-BY-4.0`) and only Markdown pages under `content/en/docs/` and `content/uk/docs/` are accepted, so logos, images, and site code are never fetched.

`make public-corpus` rebuilds the snapshot in the Git-ignored `datasets/external/public-corpus/` from the manifest alone. It asks only raw.githubusercontent.com at the pinned commit, follows no redirect, accepts no compressed body, reads no more than the pinned size, and times out each request. A file is written, through a temporary file and a rename, only when its bytes match; a mismatch raises `ChangedFile` naming the Document, and a file the manifest does not list raises `UnexpectedFile` before any download. A second run downloads nothing. Nothing retries: after a failure, running the command again is the retry and fetches only what is still missing. The snapshot also gets the license text and an `ATTRIBUTION.md` naming the authors, license, commit, and every file.
```

**Перевірка.** `make docs-check` проходить.

## Крок 7 — Запустити перевірки і навмисно їх зламати

**У цьому кроці без програмування.**

Цей крок доводить, що перевірки можуть падати, а не лише проходити.

1. Запустіть по черзі: `make format-check`, `make lint`, `make typecheck`, `make test-unit`, `make docs-check`.
2. **Пропустити перевірку байтів.** У `fetch_snapshot` тимчасово замініть умову `if len(content) != ...` на `if False:`. Запустіть `uv run pytest tests/test_evaluation_public_corpus.py -q`. Очікувано: 2 падіння, варіанти «того самого розміру» і «коротший» тесту `test_a_changed_upstream_file_is_refused_and_not_written`. Варіант «довший» і далі проходить, бо його раніше зупиняє межа розміру в `_download`. Поверніть як було.
3. **Дозволити будь-який вміст теки.** У `_refuse_unexpected` тимчасово поставте `return` першим рядком. Очікувано: падають `test_an_unlisted_file_is_refused_before_any_download` і `test_a_file_in_an_unreadable_folder_cannot_pass`. Поверніть як було.
4. **Виконувати переспрямування.** У `_download` тимчасово змініть `follow_redirects=False` на `follow_redirects=True`. Очікувано: падає варіант з переспрямуванням тесту `test_fetch_refuses_a_reply_that_is_not_the_file`, бо клієнт запитав другу адресу. Поверніть як було.
5. **Схвалити некомерційну ліцензію.** Тимчасово додайте `"CC-BY-NC-4.0"` до `APPROVED_LICENSES`. Очікувано: падає `test_selection_refuses_an_unapproved_license`. Поверніть як було.

Порада: якщо навмисний злам ніби не діє, запускайте з `PYTHONDONTWRITEBYTECODE=1`. Правка без зміни розміру протягом однієї секунди може використати старий скомпільований файл.

**Перевірка.** Після повернення всі перевірки проходять, а кожен злам падав, поки був на місці.

## Контрольний список

- [ ] `datasets/public-corpus/selection.json` називає репозиторій, повний хеш коміту, `CC-BY-4.0` і 22 сторінки.
- [ ] `src/knowledge_service/evaluation_public_corpus.py` існує і проходить перевірку типів.
- [ ] `tests/test_evaluation_public_corpus.py` проходить, а живий тест пройшов один раз.
- [ ] `scripts/fetch_public_corpus.py` і цілі `public-corpus`, `public-corpus-manifest` існують; Git ігнорує `datasets/external/`.
- [ ] `datasets/public-corpus/manifest.json` закомічено: 44 Documents, один запис ліцензії, жодного тексту сторінок.
- [ ] `make public-corpus` показує 45 завантажених на новій теці і 0 завантажених при другому запуску.
- [ ] Маніфест з одним зміненим хешем відхиляється з `ChangedFile`, що називає Document.
- [ ] `ATTRIBUTION.md` у знімку називає авторів, ліцензію, коміт і кожен файл.
- [ ] `docs/evaluation.md` має розділ "Public corpus", і `make docs-check` проходить.
- [ ] Форматування, лінт, типи і модульні тести проходять; усі чотири навмисні злами падали, поки були на місці.
- [ ] Ви можете сказати, що довело б хибність цього дизайну (останнє питання для роздумів).

Коли закінчите, поділіться своєю реалізацією або виводом помилок, і я зроблю рев'ю.

## Питання для роздумів

1. `make public-corpus` надрукувала "snapshot verified" і завершилася. Назвіть один спосіб, яким корпус усе ще може бути неправильним для оцінювання після цього моменту і якого не помітить жодна перевірка тут. (Подумайте про українську сторінку, що є старим перекладом своєї англійської пари.)
2. Ви натискаєте Ctrl+C, поки завантажується 30-й файл. Що лежить у теці після цього, що зробить наступний запуск і чому напівзавантажену сторінку ніколи не буде використано?
3. Завантаження не має циклу повторів. Хто повторює спроби і чому автоматичний повтор не допомагає, коли помилка — `ChangedFile`?
4. Чому завантаження просить `ee8a16e8...`, а не `main`? Що означав би за три місяці випадок, написаний сьогодні, якби він просив `main`?
5. Pull request додає `"CC-BY-SA-4.0"` до `APPROVED_LICENSES`, щоб підключити нове джерело. На яке питання має відповісти рецензент, перш ніж схвалити його?
6. Що спростувало б цей дизайн? Наприклад: якби два завантаження того самого коміту колись дали різні байти, або якби GitHub перестав віддавати файли за хешем коміту. Що кожне з цього сказало б вам і що ви змінили б?
