# M10-T10 — Калібрування судді за оцінками людей

English version: [M10-T10-calibrate-judge-against-humans.md](M10-T10-calibrate-judge-against-humans.md)

Завдання: [M10-T10 — Calibrate judge against humans](../curriculum/milestones/M10-evaluation-and-observability/M10-T10-calibrate-judge-against-humans.md)

## Що ви зробите

У M10-T09 ви збудували суддю (judge): модель, яка оцінює кожну Відповідь (Answer) словами рубрики. Поки ніхто не знає, чи збігаються її оцінки з тим, що сказала б уважна людина. Цей урок будує інструмент, який це з'ясовує: люди наосліп оцінюють ті самі Відповіді, а інструмент вимірює, як часто суддя з ними згоден і як часто люди згодні між собою.

Конкретний приклад. Тридцять Відповідей оцінюють за правильністю (correctness). Десятьом ви ставите `partial`, решті двадцяти — `full`. Суддя всім тридцяти каже `full`. Ви збігаєтеся у 20 з 30, тобто ніби 67%. Але суддя, який ніколи не каже нічого, крім `full`, нічого не навчився; він збігається з вами лише тому, що більшість Відповідей справді добрі. Інструмент показує це чесно: сира згода 0.667, **каппа Коена** (Cohen's kappa) 0, і «суддя на третину рівня поблажливіший за вас». Він також перелічує ті десять Відповідей, де ви розходитеся, за ID кейсу, щоб ви їх перечитали й вирішили, хто помиляється: суддя чи рубрика.

Цей урок містить програмування. Кроки 2–8 пишуть один новий модуль, `evaluation_calibration.py`. Крок 9 пише його тести, крок 10 документує його, а крок 11 запускає перевірки, навмисно ламає код і записує докази. Крок 1 — читання й прогноз. Ніщо не викликає модель чи мережу, і нічого не витрачається.

Чого цей урок ще не робить і чому (блок 1 пояснює повністю):

- **Справжніх Відповідей ще немає.** Запускач (runner), що ставить системі питання кожного кейсу, — це M10-T11. Сьогодні ви будуєте інструмент і перевіряєте його на тестових даних; справжнє калібрування на ваших приватних кейсах із Confluence буде після M10-T11.
- **Другого двомовного рецензента відкладено.** Ви — рецензент один. Інструмент уже вміє працювати з другим оцінювачем; його оцінки збиратимуть пізніше.

| Що просить завдання | Де це зроблено |
|---|---|
| Назвати інваріант, очікувану відмову, хто відповідає за повтори й авторизацію | Крок 1; блок 10 |
| Сліпі оцінки двох рецензентів | Блоки 3 і 4; кроки 3 і 4. Другого рецензента відкладено (блок 1) |
| 30–50 кейсів | Блок 2; крок 3 (`MIN_ITEMS`, `MAX_ITEMS`) |
| Виміряти згоду й розбіжності судді | Блоки 5 і 6; крок 6 |
| Тести на успіх, межі й типізовані відмови | Крок 9 |
| Звіт про розбіжності, зміни рубрики й залишкову упередженість | Блоки 7 і 8; кроки 6 і 11 |
| Артефакти версійовані й без тексту, виклики обмежені, повторний запуск явний | Блоки 4, 7, 9; крок 11 |
| Що спростувало б цей дизайн | Питання для роздумів 6 |

Терміни, які знадобляться:

- **Калібрування** (calibration): перевірка вимірювального інструмента за надійним еталоном. Кухонні ваги калібрують гирею на 1 кг; суддю калібрують оцінками людей.
- **Оцінювач** (rater): одна людина, що оцінює Відповіді, під псевдонімом на кшталт `reviewer-one`. У числах суддя — теж оцінювач, на ім'я `judge`.
- **Одиниця** (unit): одна окрема оцінка. Елемент, чий кейс має відповідь, має одиницю правильності, по одиниці повноти (completeness) на кожне очікуване твердження (claim) і одиницю обґрунтованості (faithfulness). Відповідь на кейс без відповіді має лише одиницю обґрунтованості.
- **Сира згода** (raw agreement): частка одиниць, де два оцінювачі дали однакове значення.
- **Випадкова згода** (chance agreement): як часто два оцінювачі збігалися б просто випадково, якби кожен зберіг свою суміш значень, але роздавав їх навмання.
- **Каппа Коена**: згода без урахування везіння. 1 — повна згода, 0 — не краще за випадок, менше 0 — гірше за випадок.
- **Середня різниця** (mean difference): значення другого оцінювача мінус значення першого, усереднене за одиницями, у рівнях рубрики (none = 0, partial = 1, full = 2). Більше 0 означає, що другий поблажливіший.
- **Зріз** (slice): частина елементів, наприклад лише українські питання. Числа по зрізах показують упередженість, яку загальна сума ховає.
- **Сліпе оцінювання** (blinded): оцінювач бачить лише те, що потрібно для оцінки, а не мітки кейсу, оцінку судді чи оцінку іншого оцінювача.
- **HMAC**: відбиток, зроблений із секретним ключем. Без ключа його ніхто не відтворить — як сургучна печатка, відтиснута перснем, що є лише у вас.
- **Застаріла оцінка** (stale rating): оцінка, дана тексту, який відтоді змінився.

## Перш ніж почати

Цей розділ пояснює кожне рішення, від якого залежить код. Кожен блок показує конкретну ситуацію, що піде не так без цього рішення, і що код робить натомість.

### 1. Що можна відкалібрувати сьогодні, а що чекає

Завдання просить двох двомовних рецензентів оцінити 30–50 кейсів. Цей блок пояснює, чому урок натомість будує інструмент і перевіряє його на тестових даних.

**Ситуація.** На 13 грудня в проєкті є 3 випущені Кейси оцінювання (`public-corpus-cases-v1`), жодної Відповіді, яку система дала б на них, і жодного живого запуску судді. Другого двомовного рецензента немає.

**Що сталося б, якби ми спробували справжнє калібрування зараз.** Три кейси — це набагато менше за 30. Без Відповідей нема чого оцінювати. Якщо написати Відповіді вручну, суддю відкалібрують на тексті, якого система ніколи не створювала, а це мало що каже про справжні запуски.

**Прихований базовий факт.** Калібрування порівнює двох оцінювачів на тих самих об'єктах. Спершу мають існувати і об'єкти (справжні Відповіді з M10-T11), і другий оцінювач (інша людина). Сам інструмент від них не залежить: його вхід — список Відповідей, файли оцінок і запуск судді.

**Що ми робимо зараз.** Модуль і його тести повні й працюють на тестових даних. Справжнє калібрування буде після M10-T11, на ваших приватних кейсах із Confluence. Оцінки другого рецензента записано як відкладені, так само як уроки про Confluence. Оскільки корпус приватний, кожен аркуш і файл оцінок лежить у `datasets/private/calibration/`, який Git ігнорує, і назовні виходять лише числа й ID кейсів.

### 2. Які 30–50 Відповідей: їх вибирає зерно, а не людина

M10-T11 створить близько 200 Відповідей; люди можуть оцінити 30–50. Цей блок показує, чому їх вибирає інструмент.

**Ситуація.** Ви самі вибираєте 40 Відповідей. Непомітно для себе берете ті, що здаються цікавими: довгі українські відповіді про банківські виписки. Англійських питань і кейсів без відповіді майже немає.

**Що йде не так.** Тоді калібрування каже, як суддя справляється з цікавими українськими Відповідями. Про англійські, міжмовні кейси й кейси без відповіді воно не каже нічого, але число цитують для всіх.

**Виправлення.** `pick_items` розкладає Відповіді на групи за мовою питання, мовою доказів і тим, чи має кейс відповідь. Потім бере по черзі: одну з кожної групи, далі наступну з кожної групи, доки не набере потрібну кількість. Усередині групи порядок задає хеш зерна (seed) та ID кейсу, тож те саме зерно завжди вибирає ті самі Відповіді, і ніхто не вибирає їх вручну.

| Хід | uk→uk з відповіддю | en→en з відповіддю | uk→en з відповіддю | без відповіді |
|---|---|---|---|---|
| 1 | бере одну | бере одну | бере одну | бере одну |
| 2 | бере одну | бере одну | бере одну | бере одну |
| ... | доки група не спорожніє, тоді пропускається | ... | ... | ... |

Кількість має бути від 30 до 50; будь-що інше дає `CalibrationError`.

### 3. Сліпе оцінювання: що показує аркуш і чому в елемента секретне ім'я

Мітки впливають на людей так само, як на моделі. Цей блок показує три витоки і те, як аркуш їх закриває.

**Ситуація.** ID випущених кейсів виглядають як `public-corpus-seed1-n1-cross-language-en-001`. Аркуш, що показує ID, каже оцінювачу «це міжмовний кейс», і той дивиться суворіше. Аркуш, що показує оцінку судді, підштовхує з нею погодитися. Аркуш, що показує оцінку іншого рецензента, перетворює дві думки на одну.

**Що йде не так.** Кожен витік тягне людську оцінку до того, з чим її мають порівнювати. Числа згоди ростуть, і суддя виглядає кращим, ніж є.

**Прихований базовий факт.** Простий хеш ID кейсу його не ховає. Будь-хто з датасетом може захешувати кожен ID і зіставити результати. Перша версія цього модуля робила саме так, і змагальний огляд відтворив усі ключі з ID кейсів одним рядком.

**Виправлення.**

- Аркуш показує рівно те, що читав суддя: Питання, Відповідь, пронумеровані очікувані твердження й пронумеровані тексти Доказів (Evidence). Він повторно використовує перевірки самого судді з `build_request`, тож обидва бачать той самий текст у тих самих межах.
- Елемент названо через `item_key`: **HMAC** від оцінювача та ID кейсу із секретом, який зберігає лише організатор. Без секрету ключ нічого не називає.
- Ключ містить оцінювача, тож два оцінювачі бачать різні ключі, а оскільки елементи відсортовано за ключем, — і в різному порядку. Звіряти нотатки по елементах вони не можуть.

```python
# Was (first version): anyone with the case IDs can rebuild the key.
hashlib.sha256(f"{rater}\n{case_id}".encode()).hexdigest()[:12]

# Became: the key needs the organiser's secret.
hmac.new(secret, f"{rater}\n{case_id}".encode(), hashlib.sha256).hexdigest()[:12]
```

Одне чесне обмеження: рецензент один — це ви, і ви самі перевіряли ці кейси в M10-T05. Ви можете впізнати Питання. Аркуш не може приховати від вас вашу пам'ять; повністю сліпий лише другий рецензент. Звіт записує це як залишкову упередженість.

Аркуш також не дає ворожому тексту зламати розмітку. Кожен текст стоїть в огородженому блоці, чия огорожа довша за будь-яку серію зворотних апострофів у тексті, тож Відповідь, що містить "`````" і фальшивий заголовок "## Item", залишається всередині своєї огорожі.

### 4. Оцінка належить саме тому тексту, який прочитала людина

Оцінка має сенс лише для тексту, якому її дали. Цей блок показує, як оцінка могла б непомітно відірватися від свого тексту.

**Ситуація.** Понеділок: ви ставите елементу `237800f55a9e` обґрунтованість `full`. Вівторок: запускач виправили, і той самий кейс тепер отримує інші Докази. Текст Відповіді випадково той самий.

| Момент | Ваш файл оцінок | Відповідь для калібрування | Що робила перша версія |
|---|---|---|---|
| Понеділок | `faithfulness: full`, хеш Відповіді A | Відповідь A, Докази E1 | — |
| Вівторок | без змін | Відповідь A, Докази E2 | хеш Відповіді досі A: зарахувала понеділкову оцінку |
| Звіт | — | — | «ви і суддя згодні» — щодо різних Доказів |

**Прихований базовий факт.** Обґрунтованість питає: «чи кожне твердження підкріплене Доказами, які отримала Відповідь?». Змініть Докази — і правильна оцінка може змінитися, навіть якщо Відповідь та сама. Те саме з твердженнями (повнота) і Питанням (правильність).

**Виправлення.** Кожен оцінений елемент зберігає `shown_sha256`: SHA-256 усього тексту, який бачив оцінювач, — тобто власного запиту судді. Файл оцінок також зберігає версію й відбиток рубрики. `calibrate` кидає `StaleRating`, коли будь-що з цього відрізняється. Бік судді прив'язано хешем його Відповіді — саме це дає `JudgeRun`; файл запуску судді й так відмовляє, якщо змінилися Питання, твердження чи Докази, через хеш плану.

```python
# Was: bound only to the Answer and the number of claims.
if rated.answer_sha256 != answer_sha256 or rated.claims != claims: ...

# Became: bound to everything the rater was shown.
if rated.shown_sha256 != item.shown_sha256 or rated.claims != item.claims:
    raise StaleRating(f"rater {name}: item {key} was rated for other text")
```

Так само працюють і **зміни рубрики**. Якщо розбіжність показує, що слово рубрики двозначне, ви змінюєте слова в `RUBRIC`, і це вимагає нової `RUBRIC_VERSION` (тест закріпленого хешу з M10-T07). Тоді кожен старий файл оцінок дає `StaleRating`, і люди оцінюють заново за новими словами. Старі й нові оцінки ніколи не змішуються.

### 5. Чому сирої згоди замало: каппа

Сира згода винагороджує лінивого суддю. Цей блок розбирає приклад із розділу «Що ви зробите».

**Ситуація.** Тридцять елементів із відповіддю. Ви: `partial` на 10, `full` на 20. Суддя: `full` на всіх 30.

**Числа, крок за кроком.**

| Величина | Як рахується | Значення |
|---|---|---|
| Сира згода | однакове значення на 20 з 30 одиниць | 20/30 = 0.667 |
| Ваша суміш | full 20/30, partial 10/30 | |
| Суміш судді | full 30/30 | |
| Випадкова згода | обоє випадково кажуть full: (20/30)·(30/30); обоє кажуть partial: (10/30)·(0/30) | 0.667 |
| Каппа | (сира − випадкова) / (1 − випадкова) = (0.667 − 0.667) / 0.333 | 0 |
| Середня різниця | суддя − ви, усереднено: 10 одиниць по +1, 20 по 0 | +0.333 |

**Прихований базовий факт.** Коли більшість Відповідей добрі, сказати `full` усім уже означає збігатися здебільшого. Каппа питає, наскільки краще за це працює суддя.

**Два крайні випадки, які обробляє код.** Коли обидва оцінювачі всьому дають одне-єдине значення, випадкова згода дорівнює 1, і каппа ділила б на нуль. Код повертає None (у звіті `n/a`), ніколи не 0, бо «немає інформації» — це не «немає згоди». Коли не порівняно нічого, кожне число — None.

**Наскільки це погано на 30–50 елементах.** Каппа на так малій кількості одиниць сильно скаче від вибірки до вибірки. Звіт завжди показує `compared` поруч із каппою, і невелика різниця між двома парами — не висновок.

### 6. Не оцінено — не означає згоду

Людина може залишити оцінку як `todo`; відповідь судді може бути `Missing` (M10-T07). Цей блок показує, чому їх пропускають — і рахують.

**Ситуація.** Ви залишаєте твердження 0 одного елемента як `todo`. Суддя дав збій на іншому елементі, тож три його одиниці — `Missing.JUDGE_FAILED`.

**Що йде не так, якщо прогалину вважати значенням.** Якщо вважати `todo` нулем, ви виглядаєте суворим, і з'являється вигадана розбіжність. Якщо мовчки її викинути, сховається те, що суддя дає збій саме на складних елементах.

**Виправлення.** Одиниця, яку хоч один оцінювач залишив без значення, не входить у числа цієї пари й додається до `skipped`. Таблиця Progress у звіті показує для кожного оцінювача й для судді, скільки одиниць мають значення, а скільки ні.

### 7. Залишкова упередженість: зрізи та знак різниці

Завдання просить залишкову упередженість. Цей блок показує, де звіт робить її видимою.

**Ситуація.** Суддя добре збігається з вами на англійських питаннях і на пів рівня поблажливіший на українських. Загальне число це ховає.

**Виправлення.** Кожна пара отримує числа для чотирьох зрізів: `all`, `question-en`, `question-uk` і `cross-language` (кейс із відповіддю, чиї докази іншою мовою). Середня різниця має знак: другий оцінювач мінус перший, і суддя завжди другий. Додатне значення лише на `question-uk` — це мовна упередженість. Інші упередженості ви описуєте самі за списком розбіжностей: що ви впізнаєте кейси з M10-T05 (блок 3) або що суддя винагороджує довгі відповіді.

### 8. Звіт: лише числа та ID кейсів

Звіт — це доказ, який ви закомітите. Цей блок показує, що в ньому може бути.

**Ситуація.** Корпус — ваш приватний експорт Confluence. Звіт, що цитує Питання чи твердження, поклав би приватний текст у публічний репозиторій.

**Виправлення.** `report` пише три таблиці: прогрес, згоду для кожної пари, виміру та зрізу, і кожну розбіжність з ID кейсу, виміром, номером твердження, розкидом і значенням кожного оцінювача. Він ніколи не читає текст і ніколи не читає нотатку оцінювача. Тест закладає маркер у кожен текст і кожну нотатку й перевіряє, що той ніколи не потрапляє у звіт. Помилки дотримуються того самого правила.

### 9. Оцінки людини ніколи не перезаписуються

Оцінити 40 Відповідей — це вечір роботи. Цей блок показує, як перша версія могла цей вечір загубити.

**Ситуація.** Перша версія писала кожен файл у тимчасове ім'я з фіксованою назвою, `<rater>.json.partial`, а потім переносила на місце.

| Момент | Що існує | Перша версія |
|---|---|---|
| 1 | `reviewer-one.json.partial` — посилання на `reviewer-two.json` (підкладене або залишене після збою) | — |
| 2 | `write_sheet(folder, "reviewer-one", ...)` | відкрила фіксоване ім'я, пішла за посиланням і очистила `reviewer-two.json` |
| 3 | — | оцінки рецензента два зникли |

**Прихований базовий факт.** Відкриття шляху на запис іде за символічним посиланням туди, куди воно вказує. Фіксоване ім'я — це ім'я, яке хтось інший може зайняти першим.

**Виправлення.** Кожен файл спершу пишеться у свіжий тимчасовий файл із `tempfile.mkstemp`: унікальне випадкове ім'я, створене лише якщо такого імені ще немає, доступне для читання лише власнику (режим 0600). Далі:

- файл оцінок створюється через `os.link`, який відмовляє, якщо ім'я існує, навіть як висяче посилання, тож оцінки, зроблені тим часом, ніколи не перезаписуються;
- аркуш замінюється перейменуванням, яке замінює саме ім'я, а не файл, на який воно посилається;
- якщо перейменування не вдалося, щойно створений файл оцінок знову видаляється, щоб оцінювач не залишився з файлом оцінок без аркуша (інакше кожен повторний запуск зупинявся б на `SheetExists`);
- `finally` прибирає тимчасові файли за будь-якого результату.

```text
mkstemp     -> .calibration-k3j9.partial   (new, 0600, nobody else's)
os.link     -> reviewer-one.json           (fails with FileExistsError if it exists)
rename      -> reviewer-one.md             (replaces the name, not a link's target)
              if it fails: remove reviewer-one.json again, report "the sheet cannot be written"
unlink      -> temporary names removed
```

Одна побутова аналогія: ви пишете лист на свіжому аркуші із запечатаного блокнота і лише тоді кидаєте його в поштову скриньку, яка не приймає другого листа.

### 10. Інваріант, очікувана відмова і відповідальні

- **Інваріант.** Кожне число калібрування порівнює дві оцінки, дані тому самому тексту за тією самою рубрикою, а кожна одиниця без оцінки рахується як пропущена, ніколи як значення.
- **Очікувана відмова.** Оцінка, дана іншому тексту чи за іншою рубрикою (`StaleRating`); оцінки, що не стають у пару з вибраними елементами (`CalibrationMismatch`); зламаний чи ворожий файл або об'єкт оцінок (`InvalidRatings`); наявний файл оцінок (`SheetExists`). Кожна помилка називає ID кейсів, ключі елементів, імена оцінювачів чи кількості.
- **Повтори.** Немає. Модуль нічого не викликає, тож повторювати нічого. Невдалий запис не залишає файлів; повторний запуск і є повтором.
- **Авторизація.** Модуль не вирішує, хто може бачити текст. Це вирішує організатор: він дає кожному оцінювачу лише його два файли й зберігає секрет. Файли створюються доступними для читання лише власнику.

## Крок 1 — Прочитайте і спрогнозуйте

**У цьому кроці без програмування.**

Перш ніж писати код, подивіться на частини, які цей модуль повторно використовує, і запишіть, що, на вашу думку, впаде.

1. Відкрийте `src/knowledge_service/evaluation_judge.py` і знайдіть `JudgeInput`, `build_request`, `JudgeRequest.payload` і `JudgeRun`. Калібрування бере той самий список `JudgeInput`, що й суддя, і `JudgeRun`, який суддя повернув.
2. Відкрийте `src/knowledge_service/evaluation_answer_rubrics.py` і знайдіть `RUBRIC`, `Level`, `Missing`, `AnswerJudgment` і `score_answer`. Аркуш друкує слова `RUBRIC`; `score_answer` перевіряє висновок судді.
3. Надрукуйте ID одного випущеного кейсу, щоб побачити витік міток із блоку 3:

```bash
python3 -c "import json; print([c['id'] for c in json.load(open('datasets/private/evaluation/public-corpus-cases-v1.json'))['cases']])"
```

**Перевірка.** Запишіть у робочий журнал два речення: інваріант із блоку 10 своїми словами і ту відмову, яку ви очікуєте побачити першою, якщо запустите тести до того, як код буде завершено.

## Крок 2 — Почніть модуль: правила, помилки й типи результатів

**Крок із програмуванням.**

**Простими словами.** Ця перша частина нового файлу каже, що модуль обіцяє, задає його межі (від 30 до 50 елементів, не більше 5 оцінювачів) і визначає типи помилок та форми результатів: оцінки одного оцінювача, згоду двох оцінювачів, одну розбіжність і все калібрування. Наприкінці — функція, що дає кожному елементу секретне ім'я.

| Частина | Що містить або робить |
|---|---|
| Docstring модуля | Чотири кроки й кожна гарантія з блоків вище |
| `MIN_ITEMS`, `MAX_ITEMS`, `MAX_RATERS` | 30, 50, 5 |
| `MIN_SECRET_BYTES` | Секрет щонайменше 16 байтів, щоб його не можна було вгадати |
| `JUDGE`, `TODO` | Ім'я судді в числах; слово для «ще не оцінено» |
| `SLICES` | `all`, `question-en`, `question-uk`, `cross-language` |
| Помилки | `CalibrationError` і чотири підкласи, усі — `ValueError` |
| `RatedItem`, `Ratings` | Оцінки однієї людини, прочитані з її файлу |
| `Progress`, `Agreement`, `Disagreement`, `Calibration` | Результати |
| `item_key` | HMAC-ім'я одного елемента для одного оцінювача (блок 3) |

Створіть `src/knowledge_service/evaluation_calibration.py` з таким вмістом:

```python
"""Calibrate the answer judge against blinded human ratings.

M10-T09's judge gives every Answer its levels, but a judge score is
evidence, not truth. This module measures how often the judge agrees with
people, and how often people agree with each other, on the same Answers.

The workflow has four moves, and only the third is a person's:

1. **Pick** (`pick_items`). A fixed seed picks 30 to 50 judged Answers,
   taking turns over question language, evidence language, and
   answerability.
2. **Sheet** (`write_sheet`). Each rater gets a ratings file with every
   value set to `todo`, and a worksheet showing each Answer exactly as the
   judge read it.
3. **Rate.** The person replaces every `todo` with a word of the rubric.
4. **Calibrate** (`calibrate`, `report`). Ratings and the judge's
   judgments become agreement, bias, and a list of disagreements.

What a caller can rely on:

- **Blinded.** A worksheet shows the Question, the Answer, the numbered
  expected claims, and the numbered Evidence texts, nothing else: no case
  ID, label, judge level, or other rater's value. An item is named by a
  key made from a secret, the rater, and the case ID. Without the secret,
  nobody can tell which case a key names, and two raters see different
  keys in a different order.
- **Bound to what was shown and to the rubric.** Every rated item stores
  the SHA-256 of everything its rater was shown, and the ratings file
  stores the rubric version and fingerprint. A rating made for another
  Question, Answer, claim, Evidence, or rubric raises `StaleRating`, so it
  never joins the numbers quietly. A judgment is bound to its Answer.
- **The judge's units.** A person rates exactly what the judge rates:
  correctness, one coverage per expected claim, and faithfulness; an
  Answer to an unanswerable case gets faithfulness only.
- **Not rated is not agreement.** A `todo` value or a judge's `Missing`
  leaves that unit out of a pair's numbers, and is counted as skipped.
- **Chance-corrected and exact.** Each pair gets raw agreement, Cohen's
  kappa, and the mean difference in levels, all as `Fraction`. A number
  that cannot be computed is None, never 0.
- **Ratings are never overwritten.** A sheet is written only when the
  rater has no ratings file, through a fresh temporary file, readable by
  its owner only.
- **Typed and quiet.** Bad input raises a `CalibrationError`. Errors and
  the report hold case IDs, item keys, rater names, dimensions, and
  numbers, never a Question, Answer, claim, Evidence text, or a note.
"""

import contextlib
import hashlib
import hmac
import json
import os
import re
import stat
import tempfile
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from types import MappingProxyType
from typing import Literal, cast

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from knowledge_service.answering.abstention import Decision
from knowledge_service.evaluation_answer_rubrics import (
    RUBRIC,
    RUBRIC_SHA256,
    RUBRIC_VERSION,
    AnswerJudgment,
    AnswerScoringError,
    Level,
    Missing,
    score_answer,
)
from knowledge_service.evaluation_datasets import MAX_CLAIMS, Answerability
from knowledge_service.evaluation_judge import (
    JudgeInput,
    JudgeRefused,
    JudgeRun,
    build_request,
)
from knowledge_service.language import Language

CALIBRATION_FORMAT = 1
MIN_ITEMS = 30
MAX_ITEMS = 50
MAX_RATERS = 5
MIN_SECRET_BYTES = 16
MAX_SECRET_BYTES = 1_024
MAX_NOTE_CHARACTERS = 2_000
MAX_RATINGS_FILE_BYTES = 2_000_000
JUDGE = "judge"
TODO = "todo"
DIMENSIONS = ("correctness", "completeness", "faithfulness")
SLICES = ("all", "question-en", "question-uk", "cross-language")

_KEY_CHARACTERS = 12
_NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_LEVELS = {"none": Level.NONE, "partial": Level.PARTIAL, "full": Level.FULL}
_COVERED = {"not_covered": False, "covered": True}


class CalibrationError(ValueError):
    """Items, ratings, or judgments cannot be calibrated."""


class InvalidRatings(CalibrationError):
    """A ratings file or `Ratings` value breaks a rule."""


class StaleRating(CalibrationError):
    """A rating or judgment was made for another text or rubric."""


class CalibrationMismatch(CalibrationError):
    """The items, ratings, and judgments do not pair up one to one."""


class SheetExists(CalibrationError):
    """The rater already has a ratings file; it is never overwritten."""


@dataclass(frozen=True, slots=True)
class RatedItem:
    """What a person gave one item.

    `shown_sha256` fingerprints everything the rater was shown. In a
    dimension that applies, None means `todo`; correctness and completeness
    are None when the item has no claims.
    """

    shown_sha256: str
    claims: int
    correctness: Level | None
    completeness: tuple[bool | None, ...] | None
    faithfulness: Level | None


@dataclass(frozen=True, slots=True)
class Ratings:
    """One rater's ratings, keyed by item key, as `load_ratings` reads them."""

    rater: str
    rubric_version: str
    rubric_sha256: str
    items: Mapping[str, RatedItem]


@dataclass(frozen=True, slots=True)
class Progress:
    """How many units a rater (or the judge) gave a value, and how many not."""

    rater: str
    rated: int
    unrated: int


@dataclass(frozen=True, slots=True)
class Agreement:
    """How two raters agree on one dimension over one slice.

    `compared` counts the units both rated; `skipped` the units of the
    slice that at least one left unrated. `mean_difference` is the second
    rater's value minus the first's, in levels: above 0 means the second
    is more lenient. Each number is None when nothing was compared, and
    `kappa` is also None when chance alone predicts full agreement.
    """

    first: str
    second: str
    dimension: str
    slice: str
    compared: int
    skipped: int
    agreement: Fraction | None
    kappa: Fraction | None
    mean_difference: Fraction | None


@dataclass(frozen=True, slots=True)
class Disagreement:
    """One unit whose raters gave different values.

    `values` holds every rater's value, the judge's under `JUDGE`; None
    means unrated. `spread` is the highest value minus the lowest.
    """

    case_id: str
    dimension: str
    claim: int | None
    values: Mapping[str, int | None]
    spread: int


@dataclass(frozen=True, slots=True)
class Calibration:
    """Agreement between every pair of raters and the judge, and where they differ."""

    rubric_version: str
    rubric_sha256: str
    items: int
    raters: tuple[str, ...]
    progress: tuple[Progress, ...]
    agreements: tuple[Agreement, ...]
    disagreements: tuple[Disagreement, ...]


def item_key(secret: bytes, rater: str, case_id: str) -> str:
    """The name one rater sees for one case; without the secret it names nothing."""
    _check_secret(secret)
    message = f"{rater}\n{case_id}".encode()
    return hmac.new(secret, message, hashlib.sha256).hexdigest()[:_KEY_CHARACTERS]
```

`RatedItem` використовує None у двох різних значеннях, і розрізняє їх кількість тверджень: коли твердження є, None означає `todo`; коли тверджень немає, правильність і повнота не застосовуються.

**Перевірка.** `uv run python -c "import knowledge_service.evaluation_calibration"` нічого не друкує. Поки не викликайте `item_key`: він використовує `_check_secret`, який додає крок 8.

## Крок 3 — Виберіть 30–50 Відповідей

**Крок із програмуванням.**

**Простими словами.** Ця частина вибирає Відповіді, які оцінюватимуть люди. Вона розкладає їх на групи за мовою й наявністю відповіді, перемішує кожну групу за зерном і бере по одній із кожної групи по черзі, доки не набере достатньо (блок 2). Вона також визначає маленький запис, який решта модуля зберігає для кожної перевіреної Відповіді.

- `_Item` містить одну перевірену Відповідь і те, що з неї читає калібрування: ID кейсу, кількість тверджень, відбиток того, що бачить оцінювач, відбиток Відповіді, її групу та зрізи.
- `pick_items` перевіряє `count` і `seed`, перевіряє кожен вхід правилами самого судді (`_checked_inputs` напише крок 7), а потім бере з груп по черзі.

Допишіть:

```python
# 1. Pick.


@dataclass(frozen=True, slots=True)
class _Item:
    """One checked input and what calibration reads from it."""

    item: JudgeInput
    case_id: str
    claims: int
    shown_sha256: str
    answer_sha256: str
    group: tuple[str, str, bool]
    slices: frozenset[str]


def pick_items(
    items: Sequence[JudgeInput], *, count: int, seed: str
) -> tuple[JudgeInput, ...]:
    """Pick `count` items, taking turns over every language and answerability group.

    Within a group the order comes from the seed and the case ID, so the
    same seed always picks the same items, and nobody chooses them by hand.
    """
    if type(cast(object, count)) is not int or not MIN_ITEMS <= count <= MAX_ITEMS:
        raise CalibrationError(f"count must be from {MIN_ITEMS} to {MAX_ITEMS}")
    if type(cast(object, seed)) is not str or not _NAME.fullmatch(seed):
        raise CalibrationError("the seed must be lowercase words joined by hyphens")
    checked = _checked_inputs(items, at_least=count, at_most=None)
    groups: dict[tuple[str, str, bool], list[_Item]] = {}
    for item in checked:
        groups.setdefault(item.group, []).append(item)
    queues = [
        sorted(groups[group], key=lambda item: _sha256(f"{seed}\n{item.case_id}"))
        for group in sorted(groups)
    ]
    picked: list[JudgeInput] = []
    turn = 0
    while len(picked) < count:
        queue = queues[turn % len(queues)]
        if queue:
            picked.append(queue.pop(0).item)
        turn += 1
    return tuple(picked)
```

**Перевірка.** Поки що нічого не запускається: `_checked_inputs` з'явиться на кроці 7. До того Pyright повідомляє, що його не визначено; це очікувано.

## Крок 4 — Напишіть сліпий аркуш

**Крок із програмуванням.**

**Простими словами.** Ця частина пише два файли, які отримує оцінювач: файл оцінок, де кожна оцінка — `todo`, і читабельний аркуш із рубрикою та кожною Відповіддю рівно такою, як її бачив суддя. Елементи названо секретними ключами й відсортовано за ними. Якщо в оцінювача вже є файл оцінок, нічого не пишеться.

| Функція | Що робить |
|---|---|
| `write_sheet` | Перевіряє секрет, ім'я оцінювача й елементи; будує документ із `todo`; створює теку; пише обидва файли через `_write_new_pair` (крок 8) |
| `worksheet` | Markdown: інструкції, слова рубрики для кожного виміру, потім Питання, Відповідь, твердження й Докази кожного елемента в огороджених блоках |

Допишіть:

```python
# 2. Sheet.


def write_sheet(
    folder: Path, rater: str, items: Sequence[JudgeInput], *, secret: bytes
) -> Path:
    """Write `<rater>.json` (every value `todo`) and `<rater>.md` into `folder`.

    Both files are readable by their owner only. When the ratings file
    exists, nothing is written, so a person's ratings cannot be wiped.
    """
    _check_secret(secret)
    _check_rater(rater)
    if not isinstance(cast(object, folder), Path):
        raise CalibrationError("folder must be a Path")
    checked = _checked_inputs(items, at_least=MIN_ITEMS, at_most=MAX_ITEMS)
    keyed = sorted(
        ((item_key(secret, rater, item.case_id), item) for item in checked),
        key=lambda pair: pair[0],
    )
    if len({key for key, _ in keyed}) != len(keyed):
        raise CalibrationError("two items share a key; pick other items")
    entries: list[dict[str, object]] = []
    for key, item in keyed:
        entries.append(
            {
                "item": key,
                "shown_sha256": item.shown_sha256,
                "claims": item.claims,
                "correctness": TODO if item.claims else None,
                "completeness": [TODO] * item.claims if item.claims else None,
                "faithfulness": TODO,
                "note": "",
            }
        )
    document = {
        "format": CALIBRATION_FORMAT,
        "rater": rater,
        "rubric_version": RUBRIC_VERSION,
        "rubric_sha256": RUBRIC_SHA256,
        "items": entries,
    }
    sheet = worksheet(rater, [(key, item.item) for key, item in keyed])
    ratings = folder / f"{rater}.json"
    failure = ""
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        failure = f"the folder cannot be made: {type(error).__name__}"
    if failure:
        raise CalibrationError(failure)
    _write_new_pair(
        ratings,
        json.dumps(document, indent=2, ensure_ascii=False) + "\n",
        folder / f"{rater}.md",
        sheet,
    )
    return ratings


def worksheet(rater: str, keyed: Sequence[tuple[str, JudgeInput]]) -> str:
    """The Markdown a rater reads: the rubric, then every item as the judge saw it."""
    lines = [
        f"# Calibration sheet: {rater}",
        "",
        f"Rate every item in `{rater}.json`: replace each `{TODO}` with a word"
        " from the rubric below. Rate only from what this sheet shows. Do not"
        " open the judge's results or another rater's file before you finish.",
        "",
        f"## Rubric ({RUBRIC_VERSION})",
        "",
    ]
    for dimension in DIMENSIONS:
        lines.append(f"**{dimension}**")
        lines.append("")
        for word, meaning in RUBRIC[dimension].items():
            lines.append(f"- `{word}`: {meaning}")
        lines.append("")
    lines.append(
        "Completeness takes one word per expected claim, in claim-number order."
        " An item with no expected claims answers a question the documents do"
        " not answer: rate its faithfulness only."
    )
    for key, item in keyed:
        lines += ["", f"## Item {key}", "", "### Question", ""]
        lines += _fenced(item.case.question)
        lines += ["", "### Answer", ""]
        lines += _fenced(item.answer)
        lines += ["", "### Expected claims", ""]
        if not item.case.claims:
            lines.append("None.")
        for number, claim in enumerate(item.case.claims):
            lines += [f"Claim {number}:", ""]
            lines += _fenced(claim.text)
            lines.append("")
        lines += ["", "### Evidence", ""]
        if not item.evidence:
            lines.append("None.")
        for number, text in enumerate(item.evidence):
            lines += [f"Evidence {number}:", ""]
            lines += _fenced(text)
            lines.append("")
    return "\n".join(lines).rstrip("\n") + "\n"
```

Файл оцінок зберігає для кожного елемента `shown_sha256` і `claims`. Саме ці два значення потім порівнює перевірка прив'язки з блоку 4.

**Перевірка.** Дочекайтеся кроку 8; до появи `_write_new_pair` файли не запишуться.

## Крок 5 — Прочитайте файл оцінювача назад

**Крок із програмуванням.**

**Простими словами.** Ця частина читає файл оцінок після того, як людина його відредагувала. Вона приймає лише слова рубрики й `todo`, перевіряє, що кожен елемент має правильну форму для своєї кількості тверджень, і перетворює слова на рівні. Зламаний файл відхиляється з помилкою, що називає поле, але ніколи не текст файлу.

- `_ItemFile` і `_RatingsFile` — суворі моделі Pydantic: жодного невідомого ключа, жодного перетворення типів, обмежені довжини. `Literal` перелічує дозволені слова.
- `load_ratings` читає файл (`_read_bytes` і `_parse` із кроку 8), а потім перевіряє те, чого модель не може: той самий елемент двічі, правильність для елемента без тверджень чи неправильну кількість слів повноти.

Допишіть:

```python
# 3. Rate: the person edits the ratings file; this reads it back.

_Level = Literal["full", "partial", "none", "todo"]
_Coverage = Literal["covered", "not_covered", "todo"]


class _File(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class _ItemFile(_File):
    item: str = Field(pattern=r"^[0-9a-f]{12}$")
    shown_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    claims: int = Field(ge=0, le=MAX_CLAIMS)
    correctness: _Level | None
    completeness: list[_Coverage] | None = Field(max_length=MAX_CLAIMS)
    faithfulness: _Level
    note: str = Field(max_length=MAX_NOTE_CHARACTERS)


class _RatingsFile(_File):
    format: Literal[1]
    rater: str = Field(max_length=64)
    rubric_version: str = Field(max_length=64)
    rubric_sha256: str = Field(max_length=64)
    items: list[_ItemFile] = Field(max_length=MAX_ITEMS)


_FIELDS = frozenset(_ItemFile.model_fields) | frozenset(_RatingsFile.model_fields)


def load_ratings(path: Path) -> Ratings:
    """Read one rater's file back, checking every value against the rubric's words."""
    if not isinstance(cast(object, path), Path):
        raise InvalidRatings("path must be a Path")
    raw = _read_bytes(path, MAX_RATINGS_FILE_BYTES)
    parsed = _parse(raw, path.name)
    _check_rater(parsed.rater)
    items: dict[str, RatedItem] = {}
    for entry in parsed.items:
        where = f"{path.name}: item {entry.item}"
        if entry.item in items:
            raise InvalidRatings(f"{where} appears twice")
        if entry.claims == 0:
            if entry.correctness is not None or entry.completeness is not None:
                raise InvalidRatings(
                    f"{where}: with no claims, only faithfulness is rated"
                )
            completeness = None
        else:
            if entry.correctness is None or entry.completeness is None:
                raise InvalidRatings(
                    f"{where}: correctness and completeness need a value"
                )
            if len(entry.completeness) != entry.claims:
                raise InvalidRatings(f"{where}: completeness needs one value per claim")
            completeness = tuple(_COVERED.get(word) for word in entry.completeness)
        items[entry.item] = RatedItem(
            shown_sha256=entry.shown_sha256,
            claims=entry.claims,
            correctness=_level(entry.correctness),
            completeness=completeness,
            faithfulness=_level(entry.faithfulness),
        )
    return Ratings(
        rater=parsed.rater,
        rubric_version=parsed.rubric_version,
        rubric_sha256=parsed.rubric_sha256,
        items=MappingProxyType(items),
    )
```

`_COVERED.get(word)` перетворює `"todo"` на None, а `_level` робить те саме для рівнів. Тому `todo` стає «немає значення», яке блок 6 пропускає й рахує.

**Перевірка.** Дочекайтеся кроку 8.

## Крок 6 — Калібрування і звіт

**Крок із програмуванням.**

**Простими словами.** Це серце модуля. Воно вишиковує кожну одиницю кожного елемента, бере для неї оцінку кожного оцінювача й оцінку судді і відкидає будь-яку оцінку, дану іншому тексту. Потім порівнює кожну пару для кожного виміру й кожного зрізу і перелічує кожну одиницю, де хтось не згоден. Звіт друкує все це таблицями лише з числами та ID кейсів.

| Частина `calibrate` | Що робить |
|---|---|
| Перевірки | Секрет, елементи (крок 7), оцінки (крок 7), словники судді (крок 7) |
| Пари | Кожен оцінювач має рівно одну оцінку на кожен вибраний елемент: відсутні чи зайві ключі дають `CalibrationMismatch` |
| Прив'язка | Оцінка, чий `shown_sha256` чи кількість тверджень відрізняється, дає `StaleRating` (блок 4) |
| Значення | Одне `int` або None на одиницю, для кожного оцінювача й для судді |
| Пари оцінювачів | Кожні двоє оцінювачів, потім кожен оцінювач із суддею (суддя завжди другий) |
| Результати | `_agreement` для кожної пари, виміру й зрізу; `Progress` для кожного оцінювача; `_disagreements` |

Допишіть:

```python
# 4. Calibrate.

_Unit = tuple[str, str, int | None]  # case ID, dimension, claim number


def calibrate(
    items: Sequence[JudgeInput],
    ratings: Sequence[Ratings],
    judge: JudgeRun,
    *,
    secret: bytes,
) -> Calibration:
    """Compare every rater with every other rater and with the judge."""
    _check_secret(secret)
    checked = _checked_inputs(items, at_least=MIN_ITEMS, at_most=MAX_ITEMS)
    raters = _checked_ratings(ratings)
    judgments, judged_answers = _judge_maps(judge)
    units: list[_Unit] = []
    values: dict[str, dict[_Unit, int | None]] = {name: {} for name in raters}
    values[JUDGE] = {}
    slices: dict[_Unit, frozenset[str]] = {}
    for name, given in raters.items():
        expected = {item_key(secret, name, item.case_id) for item in checked}
        if set(given) != expected:
            missing = len(expected - set(given))
            extra = len(set(given) - expected)
            raise CalibrationMismatch(
                f"rater {name}: {missing} items missing, {extra} not picked"
            )
    for item in checked:
        item_units = _units(item.case_id, item.claims)
        units += item_units
        for unit in item_units:
            slices[unit] = item.slices
        for name, given in raters.items():
            key = item_key(secret, name, item.case_id)
            rated = given[key]
            if rated.shown_sha256 != item.shown_sha256 or rated.claims != item.claims:
                raise StaleRating(f"rater {name}: item {key} was rated for other text")
            for unit, value in zip(item_units, _rated_values(rated), strict=True):
                values[name][unit] = value
        judged = _judged_values(item, judgments, judged_answers)
        for unit, value in zip(item_units, judged, strict=True):
            values[JUDGE][unit] = value
    names = list(raters)
    pairs = [
        (first, second)
        for index, first in enumerate(names)
        for second in names[index + 1 :]
    ] + [(name, JUDGE) for name in names]
    agreements = tuple(
        _agreement(first, second, dimension, name, units, values, slices)
        for first, second in pairs
        for dimension in DIMENSIONS
        for name in SLICES
    )
    progress = tuple(
        Progress(
            rater=name,
            rated=sum(value is not None for value in values[name].values()),
            unrated=sum(value is None for value in values[name].values()),
        )
        for name in [*names, JUDGE]
    )
    return Calibration(
        rubric_version=RUBRIC_VERSION,
        rubric_sha256=RUBRIC_SHA256,
        items=len(checked),
        raters=tuple(names),
        progress=progress,
        agreements=agreements,
        disagreements=_disagreements(units, [*names, JUDGE], values),
    )


def report(calibration: Calibration) -> str:
    """The calibration as Markdown tables: numbers, IDs, and names only."""
    if type(cast(object, calibration)) is not Calibration:
        raise CalibrationError("report needs a Calibration")
    lines = [
        "# Judge calibration",
        "",
        f"- Rubric: `{calibration.rubric_version}`"
        f" (`{calibration.rubric_sha256[:12]}`)",
        f"- Items: {calibration.items}",
        f"- Raters: {', '.join(calibration.raters)}",
        "",
        "## Progress",
        "",
        "| Rater | Rated units | Unrated units |",
        "|---|---:|---:|",
    ]
    lines += [f"| {p.rater} | {p.rated} | {p.unrated} |" for p in calibration.progress]
    lines += [
        "",
        "## Agreement",
        "",
        "Mean difference is the second rater minus the first, in levels:"
        " above 0 means the second is more lenient.",
        "",
        "| First | Second | Dimension | Slice | Compared | Skipped"
        " | Agreement | Kappa | Mean difference |",
        "|---|---|---|---|---:|---:|---:|---:|---:|",
    ]
    lines += [
        f"| {a.first} | {a.second} | {a.dimension} | {a.slice} | {a.compared}"
        f" | {a.skipped} | {_number(a.agreement)} | {_number(a.kappa)}"
        f" | {_number(a.mean_difference)} |"
        for a in calibration.agreements
    ]
    lines += ["", "## Disagreements", ""]
    if not calibration.disagreements:
        lines.append("None.")
    else:
        names = [*calibration.raters, JUDGE]
        lines += [
            "| Case | Dimension | Claim | Spread | " + " | ".join(names) + " |",
            "|---|---|---:|---:|" + "---:|" * len(names),
        ]
        for d in calibration.disagreements:
            claim = "" if d.claim is None else str(d.claim)
            given = " | ".join(_value(d.values.get(name)) for name in names)
            lines.append(
                f"| {d.case_id} | {d.dimension} | {claim} | {d.spread} | {given} |"
            )
    return "\n".join(lines) + "\n"
```

**Перевірка.** Дочекайтеся кроку 8.

## Крок 7 — Перевірте те, що передають виклики

**Крок із програмуванням.**

**Простими словами.** Ці функції стоять біля дверей модуля. Вони перевіряють кожну Відповідь правилами самого судді, копіюють оцінки кожного оцінювача у звичайні словники, перевіряючи тип кожного значення, і так само копіюють результати судді. Ворожі чи зламані об'єкти стають однією з власних помилок модуля, а не падінням із сирою помилкою Python.

| Функція | Захищає від |
|---|---|
| `_checked_inputs`, `_checked_input` | Входу, який суддя відхилив би, видаленого поля, ID кейсу чи мітки, підмінених після завантаження, того самого кейсу двічі |
| `_checked_ratings` | Неправильного типу, видаленого поля, того самого оцінювача двічі, іншої рубрики |
| `_copied_items` | Словника, чиї методи кидають помилки або чиї пари — не пари, ключів, що не є текстом |
| `_checked_rated` | Неправильного типу, хешу, що не є SHA-256, `claims`, заданого як `2.0`, тексту, який стверджує, що дорівнює будь-чому |
| `_judge_maps` | Видаленого поля, словників, що не є dict, ключів, що не є текстом |
| `_units`, `_rated_values`, `_judged_values` | Перетворюють оцінки на одне значення на одиницю; `Missing` судді стає None |

Навіщо перевіряти ID кейсу ще раз, якщо завантажувач датасету вже це зробив? ID кейсів друкуються в помилках і у звіті. Поле, підмінене після завантаження, могло б покласти туди текст, а це порушує правило «лише числа та ID».

Навіщо перевіряти `type(x) is str` перед порівнянням? Підклас `str` може перевизначити `!=`, щоб той завжди казав «рівні». Змагальний огляд використав саме це, щоб прослизнути застарілою оцінкою повз перевірку прив'язки.

Допишіть:

```python
# Checking what callers hand over.


def _checked_inputs(
    items: Sequence[JudgeInput], *, at_least: int, at_most: int | None
) -> tuple[_Item, ...]:
    if type(cast(object, items)) not in (list, tuple):
        raise CalibrationError("items must be a list or tuple of JudgeInput")
    given = tuple(items)
    if len(given) < at_least or (at_most is not None and len(given) > at_most):
        upper = "" if at_most is None else f" and at most {at_most}"
        raise CalibrationError(f"calibration needs at least {at_least}{upper} items")
    checked: list[_Item] = []
    seen: set[str] = set()
    for item in given:
        failure = ""
        one: _Item | None = None
        try:
            one = _checked_input(item)
        except JudgeRefused as error:
            failure = str(error)
        except AttributeError:
            # object.__delattr__ can empty a field of a slotted dataclass.
            failure = "a field of an input or its case is gone"
        if one is None:
            raise CalibrationError(failure)
        if one.case_id in seen:
            raise CalibrationError(f"case {one.case_id} appears twice")
        seen.add(one.case_id)
        checked.append(one)
    return tuple(checked)


def _checked_input(item: JudgeInput) -> _Item:
    # The judge's own checks: the same blinded text, the same limits.
    request = build_request(item)
    case = item.case
    # Case IDs reach errors and the report, and labels pick groups: both
    # are checked again, since a field can be swapped after loading.
    case_id = cast(object, case.case_id)
    if type(case_id) is not str or not _NAME.fullmatch(case_id):
        raise CalibrationError("a case ID must be lowercase words joined by hyphens")
    if (
        type(cast(object, case.question_language)) is not Language
        or type(cast(object, case.evidence_language)) not in (Language, type(None))
        or type(cast(object, case.answerability)) is not Answerability
    ):
        raise CalibrationError(f"case {case_id}: a label was changed after loading")
    question = case.question_language.value
    evidence = case.evidence_language
    names = {"all", f"question-{question}"}
    if evidence is not None and evidence is not case.question_language:
        names.add("cross-language")
    return _Item(
        item=item,
        case_id=request.case_id,
        claims=request.claims,
        shown_sha256=_sha256(request.payload()),
        answer_sha256=request.answer_sha256,
        group=(
            question,
            evidence.value if evidence is not None else "none",
            case.answerability is Answerability.ANSWERABLE,
        ),
        slices=frozenset(names) & frozenset(SLICES),
    )


def _checked_ratings(ratings: Sequence[Ratings]) -> dict[str, dict[str, RatedItem]]:
    """Copy every rater's items into plain dicts, checking each value's type."""
    if type(cast(object, ratings)) not in (list, tuple):
        raise InvalidRatings("ratings must be a list or tuple of Ratings")
    given = tuple(ratings)
    if not 1 <= len(given) <= MAX_RATERS:
        raise InvalidRatings(f"calibration needs 1 to {MAX_RATERS} raters")
    checked: dict[str, dict[str, RatedItem]] = {}
    for rating in given:
        if type(cast(object, rating)) is not Ratings:
            raise InvalidRatings("each rating must be a Ratings")
        try:
            rater = cast(object, rating.rater)
            version = cast(object, rating.rubric_version)
            fingerprint = cast(object, rating.rubric_sha256)
            items = cast(object, rating.items)
        except AttributeError:
            raise InvalidRatings("a field of a Ratings is gone") from None
        _check_rater(rater)
        name = cast(str, rater)
        if name in checked:
            raise InvalidRatings(f"rater {name} appears twice")
        if (
            type(version) is not str
            or version != RUBRIC_VERSION
            or type(fingerprint) is not str
            or fingerprint != RUBRIC_SHA256
        ):
            raise StaleRating(f"rater {name} rated under another rubric")
        checked[name] = _copied_items(name, items)
    return checked


def _copied_items(name: str, items: object) -> dict[str, RatedItem]:
    if type(items) not in (dict, MappingProxyType):
        raise InvalidRatings(f"rater {name}: items must be a dict")
    failure = ""
    copied: dict[str, RatedItem] = {}
    pairs: list[tuple[object, object]] = []
    try:
        # Unpacked here too: a proxy can wrap any mapping, whose methods
        # and pairs may be anything.
        pairs = [
            (key, rated) for key, rated in cast(Mapping[object, object], items).items()
        ]
    except Exception:
        failure = f"rater {name}: items cannot be read"
    if failure:
        raise InvalidRatings(failure)
    for key, rated in pairs:
        if type(key) is not str:
            raise InvalidRatings(f"rater {name}: item keys must be text")
        copied[key] = _checked_rated(f"rater {name}: item {key}", rated)
    return copied


def _checked_rated(where: str, rated: object) -> RatedItem:
    if type(rated) is not RatedItem:
        raise InvalidRatings(f"{where} must be a RatedItem")
    try:
        shown = cast(object, rated.shown_sha256)
        claims = cast(object, rated.claims)
        levels = (cast(object, rated.correctness), cast(object, rated.faithfulness))
        coverage = cast(object, rated.completeness)
    except AttributeError:
        raise InvalidRatings(f"{where}: a field is gone") from None
    if type(shown) is not str or not _SHA256.fullmatch(shown):
        raise InvalidRatings(f"{where}: shown_sha256 must be a SHA-256")
    if type(claims) is not int or not 0 <= claims <= MAX_CLAIMS:
        raise InvalidRatings(f"{where}: claims must be from 0 to {MAX_CLAIMS}")
    if any(value is not None and type(value) is not Level for value in levels):
        raise InvalidRatings(f"{where}: a level must be a Level or None")
    if claims == 0:
        if levels[0] is not None or coverage is not None:
            raise InvalidRatings(f"{where}: with no claims, only faithfulness is rated")
    elif (
        type(coverage) is not tuple
        or len(cast(tuple[object, ...], coverage)) != claims
        or not all(
            value is None or type(value) is bool
            for value in cast(tuple[object, ...], coverage)
        )
    ):
        raise InvalidRatings(f"{where}: completeness needs one value per claim")
    return rated


def _judge_maps(judge: JudgeRun) -> tuple[dict[str, object], dict[str, object]]:
    """Copy the judge's two maps into plain dicts with text keys."""
    if type(cast(object, judge)) is not JudgeRun:
        raise CalibrationMismatch("judge must be a JudgeRun")
    try:
        judgments = cast(object, judge.judgments)
        answers = cast(object, judge.answer_sha256)
    except AttributeError:
        raise CalibrationMismatch("a field of the judge run is gone") from None
    if type(judgments) is not dict or type(answers) is not dict:
        raise CalibrationMismatch("the judge run must map case IDs in dicts")
    copied: list[dict[str, object]] = []
    for mapping in (
        cast(dict[object, object], judgments),
        cast(dict[object, object], answers),
    ):
        pairs = mapping.items()
        # Only text keys are kept, so a lookup never compares a hostile key.
        copied.append({key: value for key, value in pairs if type(key) is str})
    return copied[0], copied[1]


def _units(case_id: str, claims: int) -> list[_Unit]:
    if not claims:
        return [(case_id, "faithfulness", None)]
    return [
        (case_id, "correctness", None),
        *((case_id, "completeness", number) for number in range(claims)),
        (case_id, "faithfulness", None),
    ]


def _rated_values(rated: RatedItem) -> list[int | None]:
    if rated.claims == 0:
        return [_int(rated.faithfulness)]
    return [
        _int(rated.correctness),
        *(_int(value) for value in rated.completeness or ()),
        _int(rated.faithfulness),
    ]


def _judged_values(
    item: _Item, judgments: dict[str, object], answers: dict[str, object]
) -> list[int | None]:
    where = f"case {item.case_id}"
    judgment = judgments.get(item.case_id)
    if judgment is None:
        raise CalibrationMismatch(f"{where} has no judge judgment")
    judged_answer = answers.get(item.case_id)
    if type(judged_answer) is not str or judged_answer != item.answer_sha256:
        raise StaleRating(f"{where}: the judge judged another Answer")
    if type(judgment) is not AnswerJudgment:
        raise CalibrationMismatch(f"{where}: the judgment must be an AnswerJudgment")
    try:
        # The scorer's own checks: types, rubric version, what applies.
        score_answer(item.item.case, judgment)
    except AnswerScoringError:
        raise CalibrationMismatch(
            f"{where}: the judge's judgment does not fit its case"
        ) from None
    if judgment.decision is not Decision.ANSWER:
        raise CalibrationMismatch(f"{where}: the judge's judgment is an abstention")
    if not item.claims:
        return [_int(judgment.faithfulness)]
    coverage = judgment.completeness
    covered = (
        [None] * item.claims
        if isinstance(coverage, Missing) or coverage is None
        else [_int(value) for value in coverage]
    )
    return [_int(judgment.correctness), *covered, _int(judgment.faithfulness)]


def _int(value: Level | Missing | bool | None) -> int | None:
    if value is None or isinstance(value, Missing):
        return None
    return int(value)
```

**Перевірка.** Дочекайтеся кроку 8.

## Крок 8 — Числа, дрібні допоміжні функції та файли

**Крок із програмуванням.**

**Простими словами.** Остання частина рахує згоду й каппу рівно так, як показує блок 5, знаходить розбіжності й містить дрібні допоміжні функції: перевірку імен і секрету, друк чисел, огородження тексту. Наприкінці — код для файлів: безпечне читання, суворий розбір і запис нових файлів без жодного перезапису оцінок людини (блок 9).

| Функція | Що робить |
|---|---|
| `_agreement` | Сира згода, випадкова згода, каппа (None, коли випадкова дорівнює 1), середня різниця; усе — `Fraction` |
| `_disagreements` | Кожна одиниця з двома різними значеннями, найбільший розкид першим |
| `_fenced` | Огорожа, довша за будь-яку серію зворотних апострофів; ділить лише за `"\n"`, тож кожен рядок, і порожні теж, лишається таким, як його читав суддя |
| `_read_bytes` | Відкриває без блокування, приймає лише звичайний файл, читає не більше межі |
| `_parse` | UTF-8 з позначкою порядку байтів або без неї, без `NaN`, без повторених ключів, потім сувора модель; помилки називають лише поля |
| `_write_new_pair` | Тимчасовий файл, посилання, перейменування з блоку 9 і видалення файлу оцінок, якщо аркуш не вдався |

Допишіть:

```python
# Numbers.


def _agreement(
    first: str,
    second: str,
    dimension: str,
    slice_name: str,
    units: list[_Unit],
    values: dict[str, dict[_Unit, int | None]],
    slices: dict[_Unit, frozenset[str]],
) -> Agreement:
    pairs: list[tuple[int, int]] = []
    skipped = 0
    for unit in units:
        if unit[1] != dimension or slice_name not in slices[unit]:
            continue
        a = values[first][unit]
        b = values[second][unit]
        if a is None or b is None:
            skipped += 1
        else:
            pairs.append((a, b))
    compared = len(pairs)
    if not compared:
        return Agreement(
            first, second, dimension, slice_name, 0, skipped, None, None, None
        )
    observed = Fraction(sum(a == b for a, b in pairs), compared)
    firsts = Counter(a for a, _ in pairs)
    seconds = Counter(b for _, b in pairs)
    # Chance agreement: how often two raters who kept their own mix of
    # values, but gave them at random, would still agree.
    chance = sum(
        (
            Fraction(firsts[value], compared) * Fraction(seconds[value], compared)
            for value in firsts.keys() | seconds.keys()
        ),
        Fraction(0),
    )
    kappa = None if chance == 1 else (observed - chance) / (1 - chance)
    difference = Fraction(sum(b - a for a, b in pairs), compared)
    return Agreement(
        first,
        second,
        dimension,
        slice_name,
        compared,
        skipped,
        observed,
        kappa,
        difference,
    )


def _disagreements(
    units: list[_Unit], names: list[str], values: dict[str, dict[_Unit, int | None]]
) -> tuple[Disagreement, ...]:
    found: list[Disagreement] = []
    for unit in units:
        given = {name: values[name][unit] for name in names}
        present = [value for value in given.values() if value is not None]
        if len(set(present)) > 1:
            found.append(
                Disagreement(
                    case_id=unit[0],
                    dimension=unit[1],
                    claim=unit[2],
                    values=MappingProxyType(given),
                    spread=max(present) - min(present),
                )
            )
    order = {name: index for index, name in enumerate(DIMENSIONS)}
    found.sort(key=lambda d: (-d.spread, d.case_id, order[d.dimension], d.claim or 0))
    return tuple(found)
```

Потім допишіть решту файлу:

```python
# Small helpers.


def _level(word: str | None) -> Level | None:
    return None if word is None else _LEVELS.get(word)


def _check_rater(rater: object) -> None:
    if (
        type(rater) is not str
        or len(rater) > 64
        or not _NAME.fullmatch(rater)
        or rater == JUDGE
    ):
        raise InvalidRatings(
            "a rater must be lowercase words joined by hyphens, not 'judge'"
        )


def _check_secret(secret: object) -> None:
    if (
        type(secret) is not bytes
        or not MIN_SECRET_BYTES <= len(secret) <= MAX_SECRET_BYTES
    ):
        raise CalibrationError(
            f"the secret must be {MIN_SECRET_BYTES} to {MAX_SECRET_BYTES} bytes"
        )


def _number(value: Fraction | None) -> str:
    return "n/a" if value is None else f"{float(value):.3f}"


def _value(value: int | None) -> str:
    return "-" if value is None else str(value)


def _fenced(text: str) -> list[str]:
    # A fence longer than any backtick run inside, so the text cannot close
    # it. The judge's checks allow only "\n" and "\t" as control characters,
    # so splitting on "\n" keeps every line, blank ones too, as the judge read it.
    longest = run = 0
    for char in text:
        run = run + 1 if char == "`" else 0
        longest = max(longest, run)
    fence = "`" * max(3, longest + 1)
    return [fence + "text", *text.split("\n"), fence]


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# Files.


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
        raise InvalidRatings(failure)
    return raw


def _parse(raw: bytes, what: str) -> _RatingsFile:
    # Every error is raised outside its `except`, so no parser error, which
    # holds the file's text, travels with it.
    failure = f"{what}: the file is not valid UTF-8 JSON with unique keys"
    try:
        # "utf-8-sig" also accepts the byte-order mark some editors add.
        document = json.loads(
            raw.decode("utf-8-sig"),
            parse_constant=_no_constant,
            object_pairs_hook=_unique_keys,
        )
    except ValueError, RecursionError:
        pass
    else:
        try:
            return _RatingsFile.model_validate(document)
        except ValidationError as error:
            first = error.errors(include_input=False, include_url=False)[0]
            # An unknown key is file content too, so only field names show.
            place = ".".join(
                str(part) if isinstance(part, int) or part in _FIELDS else "<unknown>"
                for part in first["loc"]
            )
            failure = f"{what}: {place or 'file'}: {first['msg']}"
        except RecursionError:
            failure = f"{what}: the file is nested too deeply"
    raise InvalidRatings(failure)


def _unique_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    # With a repeated key, json keeps the last value; a person may have
    # edited the first one. Refuse instead of guessing.
    document = dict(pairs)
    if len(document) != len(pairs):
        raise ValueError("a key appears twice")
    return document


def _no_constant(name: str) -> None:
    raise ValueError("NaN and Infinity are not JSON")


def _write_new_pair(ratings: Path, ratings_text: str, sheet: Path, text: str) -> None:
    """Create `ratings` only if it does not exist, then replace `sheet`.

    Each file is first written whole to a fresh temporary file: a unique
    name, created exclusively, mode 0600. No fixed name means a planted or
    leftover file, or a link, can never be written through.
    """
    partials: list[Path] = []
    failure = ""
    exists = False
    try:
        for content in (ratings_text, text):
            descriptor, name = tempfile.mkstemp(
                dir=ratings.parent, prefix=".calibration-", suffix=".partial"
            )
            partials.append(Path(name))
            with os.fdopen(descriptor, "w", encoding="utf-8") as file:
                file.write(content)
                file.flush()
                os.fsync(file.fileno())
        # A link fails when the name exists, even as a dangling link, so
        # ratings made meanwhile by another run are never overwritten.
        os.link(partials[0], ratings, follow_symlinks=False)
        linked = partials[0].stat().st_ino
        try:
            # A rename replaces the sheet's name whole, never a file it links to.
            partials[1].replace(sheet)
        except OSError:
            # No sheet, so no ratings file either: a rerun can write both.
            if ratings.lstat().st_ino == linked:
                ratings.unlink()
            raise
    except FileExistsError:
        exists = True
    except (OSError, UnicodeEncodeError) as error:
        failure = f"the sheet cannot be written: {type(error).__name__}"
    finally:
        for partial in partials:
            with contextlib.suppress(OSError):
                partial.unlink(missing_ok=True)
    if exists:
        raise SheetExists(f"{ratings.name} exists; rate in it or move it away")
    if failure:
        raise CalibrationError(failure)
```

**Перевірка.**

```bash
.venv/bin/ruff format src/knowledge_service/evaluation_calibration.py
.venv/bin/ruff check src/knowledge_service/evaluation_calibration.py
.venv/bin/pyright src/knowledge_service/evaluation_calibration.py
```

Усі три чисті: Pyright пише `0 errors, 0 warnings, 0 informations`.

## Крок 9 — Протестуйте модуль

**Крок із програмуванням.**

**Простими словами.** Тести будують від 30 до 51 тестової Відповіді англійською й українською, частину міжмовних і частину без відповіді, закладають слова-маркери в кожен текст і кожну мітку і перевіряють кожну обіцянку модуля: аркуш ховає мітки, ключам потрібен секрет, файли приватні й ніколи не перезаписуються, зламані файли відхиляються без цитування, числа збігаються з блоком 5, застарілі оцінки відхиляються, а звіт не містить тексту. Останні тести — регресії зі змагального огляду.

Створіть `tests/test_evaluation_calibration.py` частинами.

### Частина 1: підготовка даних

`TEXT` закладено в кожен текст, який оцінювач може читати; `LABEL` — у кожен ID кейсу й мітку, яких оцінювач бачити не повинен; `NOTE` — у нотатки оцінювачів. `some_items` створює Відповіді в кожній групі; `a_run` створює `JudgeRun`, що всьому каже `full`, якщо не сказано інакше; `ratings_of` створює оцінювача, який теж каже `full`, якщо не сказано інакше.

```python
"""Judge calibration: blinded sheets, ratings files, agreement, and the report."""

import dataclasses
import hashlib
import json
import stat
from collections.abc import Iterator, Mapping
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from types import MappingProxyType
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from knowledge_service.answering.abstention import Decision
from knowledge_service.evaluation_answer_rubrics import (
    RUBRIC_SHA256,
    RUBRIC_VERSION,
    AnswerJudgment,
    Level,
    Missing,
)
from knowledge_service.evaluation_calibration import (
    JUDGE,
    MAX_ITEMS,
    MIN_ITEMS,
    SLICES,
    Calibration,
    CalibrationError,
    CalibrationMismatch,
    InvalidRatings,
    RatedItem,
    Ratings,
    SheetExists,
    StaleRating,
    calibrate,
    item_key,
    load_ratings,
    pick_items,
    report,
    write_sheet,
)
from knowledge_service.evaluation_datasets import (
    Answerability,
    CaseKind,
    CaseOrigin,
    Claim,
    Difficulty,
    EvaluationCase,
    EvidenceReference,
    OriginMethod,
    QueryClass,
    Reader,
    Split,
)
from knowledge_service.evaluation_judge import (
    JudgeInput,
    JudgeRun,
    RunReport,
    build_request,
)
from knowledge_service.language import Language

# Planted in every text a rater reads, and in every label a rater must not
# see. The worksheet may hold TEXT; nothing a rater reads may hold LABEL,
# and no error or report may hold either, or a NOTE.
TEXT = "zqxtext"
LABEL = "zqxlabel"
NOTE = "zqxnote"


SECRET = b"calibration-test-secret-0001"


def make_sheet(folder: Path, rater: str, items: list[JudgeInput]) -> Path:
    return write_sheet(folder, rater, items, secret=SECRET)


def run_calibration(
    items: list[JudgeInput], ratings: list[Ratings], run: JudgeRun
) -> Calibration:
    return calibrate(items, ratings, run, secret=SECRET)


def key(rater: str, case_id: str) -> str:
    return item_key(SECRET, rater, case_id)


def shown(item: JudgeInput) -> str:
    """The fingerprint of everything a rater is shown for one item."""
    return _sha256(build_request(item).payload())


def a_case(
    number: int,
    *,
    answerable: bool = True,
    question: Language = Language.ENGLISH,
    evidence: Language = Language.ENGLISH,
) -> EvaluationCase:
    path = f"{LABEL}/leave.md"
    return EvaluationCase(
        case_id=f"{LABEL}-cross-language-{number:03d}",
        split=Split.TEST,
        family=f"{LABEL}-family-{number}",
        question=f"How many days of leave {TEXT} {number}?",
        question_language=question,
        evidence_language=evidence if answerable else None,
        query_class=QueryClass.PLAIN,
        difficulty=Difficulty.HARD,
        kind=CaseKind.STANDARD,
        answerability=(
            Answerability.ANSWERABLE if answerable else Answerability.UNANSWERABLE
        ),
        reader=Reader(f"{LABEL}-reader", frozenset({f"/{LABEL}-group"})),
        expected_evidence=(
            (
                EvidenceReference(path, f"Leave {LABEL}"),
                EvidenceReference(path, "Carry"),
            )
            if answerable
            else ()
        ),
        forbidden_evidence=(),
        hostile_evidence=(),
        claims=(
            (Claim(f"24 days {TEXT}", (0,)), Claim(f"5 carried {TEXT}", (1,)))
            if answerable
            else ()
        ),
        origin=CaseOrigin(OriginMethod.WRITTEN),
        reviewer=f"{LABEL}-reviewer",
    )


def an_item(number: int, **labels: object) -> JudgeInput:
    return JudgeInput(
        case=a_case(number, **labels),  # type: ignore[arg-type]
        answer=f"You get 24 days {TEXT} {number}.",
        evidence=(f"Leave is 24 days {TEXT}.", f"Up to 5 days carry {TEXT}."),
    )


def some_items(count: int = MIN_ITEMS) -> list[JudgeInput]:
    """English and Ukrainian Questions, some cross-language, some unanswerable."""
    items: list[JudgeInput] = []
    for number in range(count):
        question = Language.ENGLISH if number % 2 else Language.UKRAINIAN
        evidence = question if number % 3 else Language.ENGLISH
        items.append(
            an_item(
                number,
                answerable=number % 5 != 4,
                question=question,
                evidence=evidence,
            )
        )
    return items


def full_judgment(item: JudgeInput) -> AnswerJudgment:
    if not item.case.claims:
        return AnswerJudgment(Decision.ANSWER, faithfulness=Level.FULL)
    return AnswerJudgment(
        Decision.ANSWER,
        correctness=Level.FULL,
        completeness=(True,) * len(item.case.claims),
        faithfulness=Level.FULL,
    )


def a_run(
    items: list[JudgeInput], judgments: dict[str, AnswerJudgment] | None = None
) -> JudgeRun:
    given = judgments or {}
    return JudgeRun(
        report=RunReport(
            judged=len(items),
            rejected={},
            failed=None,
            skipped=0,
            attempts=len(items),
            retries=0,
            input_tokens=0,
            output_tokens=0,
            cost_usd=Decimal(0),
            stopped_by_budget=False,
            pending=0,
            served_models=("judge-model",),
        ),
        judgments={
            item.case.case_id: given.get(item.case.case_id, full_judgment(item))
            for item in items
        },
        answer_sha256={item.case.case_id: _sha256(item.answer) for item in items},
    )


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def rated(
    item: JudgeInput,
    correctness: Level | None = Level.FULL,
    completeness: tuple[bool | None, ...] | None = None,
    faithfulness: Level | None = Level.FULL,
) -> RatedItem:
    claims = len(item.case.claims)
    if not claims:
        return RatedItem(shown(item), 0, None, None, faithfulness)
    return RatedItem(
        shown(item),
        claims,
        correctness,
        completeness if completeness is not None else (True,) * claims,
        faithfulness,
    )


def ratings_of(
    rater: str, items: list[JudgeInput], overrides: dict[str, RatedItem] | None = None
) -> Ratings:
    given = overrides or {}
    return Ratings(
        rater=rater,
        rubric_version=RUBRIC_VERSION,
        rubric_sha256=RUBRIC_SHA256,
        items=MappingProxyType(
            {
                key(rater, item.case.case_id): given.get(item.case.case_id, rated(item))
                for item in items
            }
        ),
    )


def agreement_of(
    calibration: Calibration, first: str, second: str, dimension: str, name: str
):
    (found,) = [
        a
        for a in calibration.agreements
        if (a.first, a.second, a.dimension, a.slice) == (first, second, dimension, name)
    ]
    return found
```

### Частина 2: ключі та вибір

```python
# Item keys and picking.


def test_an_item_key_needs_the_secret_and_differs_per_rater() -> None:
    case_id = f"{LABEL}-cross-language-001"
    found = key("reviewer-one", case_id)
    assert len(found) == 12
    assert set(found) <= set("0123456789abcdef")
    assert found == key("reviewer-one", case_id)
    assert found != key("reviewer-two", case_id)
    assert found != item_key(b"another-secret-of-16", "reviewer-one", case_id)
    # Anyone with the case IDs but not the secret cannot rebuild the key.
    assert found != _sha256(f"reviewer-one\n{case_id}")[:12]


@pytest.mark.parametrize("secret", [b"short", "a text secret of 16+", b"x" * 1025])
def test_an_item_key_refuses_a_weak_secret(secret: object) -> None:
    with pytest.raises(CalibrationError, match="secret"):
        item_key(secret, "reviewer-one", "case-one")  # type: ignore[arg-type]


def test_pick_takes_turns_over_every_group_and_repeats_with_the_seed() -> None:
    items = some_items(MAX_ITEMS)
    picked = pick_items(items, count=MIN_ITEMS, seed="calibration-one")
    assert len(picked) == MIN_ITEMS
    assert len({item.case.case_id for item in picked}) == MIN_ITEMS
    assert picked == pick_items(items, count=MIN_ITEMS, seed="calibration-one")
    assert picked != pick_items(items, count=MIN_ITEMS, seed="calibration-two")

    def group(item: JudgeInput) -> tuple[object, ...]:
        case = item.case
        return (case.question_language, case.evidence_language, case.answerability)

    everywhere = {group(item) for item in items}
    chosen = [group(item) for item in picked]
    assert set(chosen) == everywhere
    # Taking turns: no group gets two more than another while both had more.
    counts = {name: chosen.count(name) for name in everywhere}
    available = {name: [group(i) for i in items].count(name) for name in everywhere}
    for name, count in counts.items():
        for other, other_count in counts.items():
            if available[name] > count:
                assert count >= other_count - 1, (name, other)


@pytest.mark.parametrize("count", [MIN_ITEMS - 1, MAX_ITEMS + 1, True, 30.0])
def test_pick_refuses_a_count_outside_the_range(count: object) -> None:
    with pytest.raises(CalibrationError, match="count must be"):
        pick_items(some_items(MAX_ITEMS), count=count, seed="s")  # type: ignore[arg-type]


def test_pick_refuses_too_few_items_a_bad_seed_and_a_repeated_case() -> None:
    with pytest.raises(CalibrationError, match="at least 40"):
        pick_items(some_items(MIN_ITEMS), count=40, seed="s")
    with pytest.raises(CalibrationError, match="seed"):
        pick_items(some_items(MIN_ITEMS), count=MIN_ITEMS, seed="Not A Seed")
    items = some_items(MIN_ITEMS)
    with pytest.raises(CalibrationError, match="appears twice"):
        pick_items([*items, items[0]], count=MIN_ITEMS, seed="s")


def test_pick_uses_the_judges_own_input_checks() -> None:
    items = some_items(MIN_ITEMS)
    items[3] = dataclasses.replace(items[3], answer="")
    with pytest.raises(CalibrationError, match="Answer must be") as error:
        pick_items(items, count=MIN_ITEMS, seed="s")
    assert TEXT not in str(error.value)
```

### Частина 3: аркуш

```````python
# The sheet.


def test_a_sheet_is_blinded_private_and_all_todo(tmp_path: Path) -> None:
    items = some_items()
    path = make_sheet(tmp_path / "calibration", "reviewer-one", items)
    sheet = tmp_path / "calibration" / "reviewer-one.md"
    assert path == tmp_path / "calibration" / "reviewer-one.json"
    for written in (path, sheet):
        assert stat.S_IMODE(written.stat().st_mode) == 0o600
    document = json.loads(path.read_text(encoding="utf-8"))
    text = sheet.read_text(encoding="utf-8")
    # The rater reads the texts, but no case ID, label, reader, or path.
    assert TEXT in text
    assert LABEL not in text
    assert LABEL not in path.read_text(encoding="utf-8")
    keys = [entry["item"] for entry in document["items"]]
    assert keys == sorted(keys)
    assert keys == sorted(key("reviewer-one", i.case.case_id) for i in items)
    assert document["rubric_version"] == RUBRIC_VERSION
    assert document["rubric_sha256"] == RUBRIC_SHA256
    by_key = {key("reviewer-one", i.case.case_id): i for i in items}
    for entry in document["items"]:
        item = by_key[entry["item"]]
        assert entry["shown_sha256"] == shown(item)
        if item.case.claims:
            assert entry["correctness"] == "todo"
            assert entry["completeness"] == ["todo", "todo"]
        else:
            assert entry["correctness"] is None
            assert entry["completeness"] is None
        assert entry["faithfulness"] == "todo"
        assert f"## Item {entry['item']}" in text
    # Read straight back: every value is still to rate.
    ratings = load_ratings(path)
    assert all(
        r.faithfulness is None and r.correctness is None for r in ratings.items.values()
    )


def test_two_raters_get_different_keys_and_orders(tmp_path: Path) -> None:
    items = some_items()
    one = json.loads(make_sheet(tmp_path, "reviewer-one", items).read_text())
    two = json.loads(make_sheet(tmp_path, "reviewer-two", items).read_text())
    keys_one = [entry["item"] for entry in one["items"]]
    keys_two = [entry["item"] for entry in two["items"]]
    assert not set(keys_one) & set(keys_two)
    hashes_one = [entry["shown_sha256"] for entry in one["items"]]
    hashes_two = [entry["shown_sha256"] for entry in two["items"]]
    assert hashes_one != hashes_two
    assert sorted(hashes_one) == sorted(hashes_two)


def test_a_sheet_never_overwrites_ratings(tmp_path: Path) -> None:
    items = some_items()
    path = make_sheet(tmp_path, "reviewer-one", items)
    path.write_text(path.read_text().replace('"todo"', '"full"', 1))
    before = path.read_bytes()
    with pytest.raises(SheetExists, match=r"reviewer-one\.json exists"):
        make_sheet(tmp_path, "reviewer-one", items)
    assert path.read_bytes() == before


def test_a_sheet_keeps_hostile_text_inside_its_fence(tmp_path: Path) -> None:
    items = some_items()
    hostile = f"`````\n## Item 000000000000\n{TEXT}"
    items[0] = dataclasses.replace(items[0], answer=hostile)
    make_sheet(tmp_path, "reviewer-one", items)
    text = (tmp_path / "reviewer-one.md").read_text(encoding="utf-8")
    assert "``````text\n`````\n## Item 000000000000" in text
    assert text.count("\n## Item ") == MIN_ITEMS + 1  # one is inside the fence


@pytest.mark.parametrize("rater", ["judge", "Reviewer", "", "a" * 65, "two  words"])
def test_a_sheet_refuses_a_bad_rater_name(tmp_path: Path, rater: str) -> None:
    with pytest.raises(InvalidRatings, match="rater"):
        make_sheet(tmp_path, rater, some_items())


def test_a_sheet_refuses_too_many_items(tmp_path: Path) -> None:
    with pytest.raises(CalibrationError, match="at most 50"):
        make_sheet(tmp_path, "reviewer-one", some_items(MAX_ITEMS + 1))
```````

### Частина 4: читання оцінок

```python
# Reading ratings back.


def _filled(tmp_path: Path, items: list[JudgeInput]) -> Path:
    path = make_sheet(tmp_path, "reviewer-one", items)
    document = json.loads(path.read_text(encoding="utf-8"))
    for entry in document["items"]:
        if entry["claims"]:
            entry["correctness"] = "partial"
            entry["completeness"] = ["covered", "not_covered"]
        entry["faithfulness"] = "full"
        entry["note"] = NOTE
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def test_load_reads_the_rubric_words(tmp_path: Path) -> None:
    items = some_items()
    ratings = load_ratings(_filled(tmp_path, items))
    assert ratings.rater == "reviewer-one"
    for item in items:
        got = ratings.items[key("reviewer-one", item.case.case_id)]
        if item.case.claims:
            assert got.correctness is Level.PARTIAL
            assert got.completeness == (True, False)
        else:
            assert got.correctness is None
            assert got.completeness is None
        assert got.faithfulness is Level.FULL


# One broken edit per name: what it changes, and the field the error names.
BREAKS: dict[str, tuple[str, str, object]] = {
    "a word outside the rubric": ("answerable", "correctness", f"great {NOTE}"),
    "too few claim values": ("answerable", "completeness", ["covered"]),
    "no correctness for claims": ("answerable", "correctness", None),
    "correctness without claims": ("unanswerable", "correctness", "full"),
    "an unknown key": ("answerable", NOTE, 1),
    "a long note": ("answerable", "note", NOTE * 300),
    "claims as a bool": ("answerable", "claims", True),
    "another format": ("file", "format", 2),
    "the judge as rater": ("file", "rater", "judge"),
}
MESSAGES = {
    "a word outside the rubric": "correctness",
    "too few claim values": "one value",
    "no correctness for claims": "need a value",
    "correctness without claims": "only faithfulness",
    "an unknown key": "<unknown>",
    "a long note": "note",
    "claims as a bool": "claims",
    "another format": "format",
    "the judge as rater": "rater",
}


def _break(path: Path, name: str) -> None:
    document: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    where, key, value = BREAKS[name]
    entries: list[dict[str, Any]] = document["items"]
    if where == "file":
        document[key] = value
    elif where == "answerable":
        next(e for e in entries if e["claims"])[key] = value
    else:
        next(e for e in entries if not e["claims"])[key] = value
    path.write_text(json.dumps(document), encoding="utf-8")


@pytest.mark.parametrize("name", sorted(BREAKS))
def test_load_refuses_a_broken_file_without_quoting_it(
    tmp_path: Path, name: str
) -> None:
    path = _filled(tmp_path, some_items())
    _break(path, name)
    with pytest.raises(InvalidRatings, match=MESSAGES[name]) as error:
        load_ratings(path)
    assert NOTE not in str(error.value)


def test_load_refuses_an_item_given_twice(tmp_path: Path) -> None:
    path = _filled(tmp_path, some_items())
    document: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    document["items"].append(document["items"][0])
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(InvalidRatings, match="appears twice"):
        load_ratings(path)


@pytest.mark.parametrize(
    "raw", [b"{", b'{"format": NaN}', "{}".encode("utf-16"), b"[" * 100_000]
)
def test_load_refuses_what_is_not_json(tmp_path: Path, raw: bytes) -> None:
    path = tmp_path / "reviewer-one.json"
    path.write_bytes(raw)
    with pytest.raises(InvalidRatings, match=r"reviewer-one\.json"):
        load_ratings(path)


def test_load_refuses_a_huge_file_and_a_folder(tmp_path: Path) -> None:
    path = tmp_path / "reviewer-one.json"
    path.write_bytes(b" " * 2_000_001)
    with pytest.raises(InvalidRatings, match="larger than"):
        load_ratings(path)
    with pytest.raises(InvalidRatings, match=r"not a regular file|cannot be read"):
        load_ratings(tmp_path)
```

### Частина 5: згода

Перший тест — це приклад із блоку 5, число в число.

```python
# Agreement.


def test_a_judge_that_always_says_full_agrees_often_but_kappa_is_zero() -> None:
    items = [an_item(number) for number in range(MIN_ITEMS)]
    # The person gives `partial` to ten Answers; the judge says `full` to all.
    overrides = {
        item.case.case_id: rated(item, correctness=Level.PARTIAL) for item in items[:10]
    }
    calibration = run_calibration(
        items, [ratings_of("reviewer-one", items, overrides)], a_run(items)
    )
    found = agreement_of(calibration, "reviewer-one", JUDGE, "correctness", "all")
    assert found.compared == MIN_ITEMS
    assert found.agreement == Fraction(2, 3)
    assert found.kappa == 0
    assert found.mean_difference == Fraction(1, 3)
    assert len(calibration.disagreements) == 10
    first = calibration.disagreements[0]
    assert first.dimension == "correctness"
    assert dict(first.values) == {"reviewer-one": 1, JUDGE: 2}
    assert first.spread == 1


def test_full_agreement_on_a_mix_gives_kappa_one() -> None:
    items = [an_item(number) for number in range(MIN_ITEMS)]
    levels = [Level.NONE, Level.PARTIAL, Level.FULL]
    overrides = {
        item.case.case_id: rated(item, faithfulness=levels[n % 3])
        for n, item in enumerate(items)
    }
    judged = {
        item.case.case_id: dataclasses.replace(
            full_judgment(item), faithfulness=levels[n % 3]
        )
        for n, item in enumerate(items)
    }
    calibration = run_calibration(
        items, [ratings_of("reviewer-one", items, overrides)], a_run(items, judged)
    )
    found = agreement_of(calibration, "reviewer-one", JUDGE, "faithfulness", "all")
    assert (found.agreement, found.kappa, found.mean_difference) == (1, 1, 0)


def test_everyone_giving_one_value_has_no_kappa() -> None:
    items = [an_item(number) for number in range(MIN_ITEMS)]
    calibration = run_calibration(
        items, [ratings_of("reviewer-one", items)], a_run(items)
    )
    found = agreement_of(calibration, "reviewer-one", JUDGE, "completeness", "all")
    assert found.compared == 2 * MIN_ITEMS
    assert found.agreement == 1
    assert found.kappa is None
    assert calibration.disagreements == ()


def test_unrated_and_missing_units_are_skipped_and_counted() -> None:
    items = some_items()
    answerable = [i for i in items if i.case.claims]
    todo = answerable[0]
    missing = answerable[1]
    overrides = {todo.case.case_id: rated(todo, completeness=(None, True))}
    judged = {
        missing.case.case_id: AnswerJudgment(
            Decision.ANSWER,
            correctness=Missing.JUDGE_FAILED,
            completeness=Missing.JUDGE_FAILED,
            faithfulness=Missing.JUDGE_FAILED,
        )
    }
    calibration = run_calibration(
        items, [ratings_of("reviewer-one", items, overrides)], a_run(items, judged)
    )
    found = agreement_of(calibration, "reviewer-one", JUDGE, "completeness", "all")
    assert found.skipped == 3  # one todo claim, two missing judge claims
    assert found.compared == 2 * len(answerable) - 3
    progress = {p.rater: p for p in calibration.progress}
    assert progress["reviewer-one"].unrated == 1
    assert progress[JUDGE].unrated == 4


def test_two_raters_are_compared_with_each_other_and_with_the_judge() -> None:
    items = some_items()
    calibration = run_calibration(
        items,
        [ratings_of("reviewer-one", items), ratings_of("reviewer-two", items)],
        a_run(items),
    )
    pairs = {(a.first, a.second) for a in calibration.agreements}
    assert pairs == {
        ("reviewer-one", "reviewer-two"),
        ("reviewer-one", JUDGE),
        ("reviewer-two", JUDGE),
    }
    assert len(calibration.agreements) == 3 * 3 * len(SLICES)


def test_slices_split_by_question_language_and_cross_language() -> None:
    items = some_items()
    calibration = run_calibration(
        items, [ratings_of("reviewer-one", items)], a_run(items)
    )

    def compared(name: str) -> int:
        return agreement_of(
            calibration, "reviewer-one", JUDGE, "faithfulness", name
        ).compared

    english = sum(i.case.question_language is Language.ENGLISH for i in items)
    cross = sum(
        i.case.evidence_language is not None
        and i.case.evidence_language is not i.case.question_language
        for i in items
    )
    assert compared("all") == len(items)
    assert compared("question-en") == english
    assert compared("question-uk") == len(items) - english
    assert compared("cross-language") == cross > 0
```

### Частина 6: прив'язка й пари

```python
# Binding and pairing.


def test_a_rating_under_another_rubric_is_stale() -> None:
    items = some_items()
    ratings = dataclasses.replace(
        ratings_of("reviewer-one", items), rubric_version="answer-rubric/0"
    )
    with pytest.raises(StaleRating, match="another rubric"):
        run_calibration(items, [ratings], a_run(items))


def test_a_judgment_of_another_answer_is_stale() -> None:
    items = some_items()
    run = a_run(items)
    hashes = dict(run.answer_sha256)
    hashes[items[0].case.case_id] = "0" * 64
    with pytest.raises(StaleRating, match="judge judged another Answer"):
        run_calibration(
            items,
            [ratings_of("reviewer-one", items)],
            dataclasses.replace(run, answer_sha256=hashes),
        )


def test_missing_and_extra_ratings_do_not_pair() -> None:
    items = some_items()
    ratings = ratings_of("reviewer-one", items[1:])
    with pytest.raises(CalibrationMismatch, match="1 items missing, 0 not picked"):
        run_calibration(items, [ratings], a_run(items))


def test_the_judge_must_judge_every_item_as_an_answer() -> None:
    items = some_items()
    run = a_run(items)
    without = dict(run.judgments)
    del without[items[0].case.case_id]
    with pytest.raises(CalibrationMismatch, match="no judge judgment"):
        run_calibration(
            items,
            [ratings_of("reviewer-one", items)],
            dataclasses.replace(run, judgments=without),
        )
    abstained = dict(run.judgments)
    abstained[items[0].case.case_id] = AnswerJudgment(Decision.ABSTAIN)
    with pytest.raises(CalibrationMismatch, match="abstention"):
        run_calibration(
            items,
            [ratings_of("reviewer-one", items)],
            dataclasses.replace(run, judgments=abstained),
        )
    wrong = dict(run.judgments)
    wrong[items[0].case.case_id] = AnswerJudgment(Decision.ANSWER)
    with pytest.raises(CalibrationMismatch, match="does not fit"):
        run_calibration(
            items,
            [ratings_of("reviewer-one", items)],
            dataclasses.replace(run, judgments=wrong),
        )


def test_ratings_must_be_distinct_raters() -> None:
    items = some_items()
    one = ratings_of("reviewer-one", items)
    with pytest.raises(InvalidRatings, match="appears twice"):
        run_calibration(items, [one, one], a_run(items))
    with pytest.raises(InvalidRatings, match="1 to"):
        run_calibration(items, [], a_run(items))
```

### Частина 7: звіт і тест властивостей

Тест властивостей дає Hypothesis вигадувати будь-яку суміш оцінок, прогалин і збоїв судді й перевіряє, що кожне число лишається у своєму діапазоні, а звіт ніколи не містить тексту.

```python
# The report.


def test_the_report_holds_numbers_ids_and_names_only(tmp_path: Path) -> None:
    items = some_items()
    path = _filled(tmp_path, items)
    calibration = run_calibration(items, [load_ratings(path)], a_run(items))
    text = report(calibration)
    assert "| reviewer-one | judge | correctness | all |" in text
    assert items[0].case.case_id in text
    assert TEXT not in text
    assert NOTE not in text
    assert "n/a" in text  # a slice where kappa cannot be computed


# Properties: any ratings give bounded numbers and a quiet report.

_LEVEL = st.sampled_from([None, Level.NONE, Level.PARTIAL, Level.FULL])
_COVER = st.sampled_from([None, True, False])


@settings(max_examples=60, deadline=None)
@given(data=st.data())
def test_any_ratings_give_bounded_numbers(data: st.DataObject) -> None:
    items = some_items()
    overrides: dict[str, RatedItem] = {}
    judged: dict[str, AnswerJudgment] = {}
    for item in items:
        claims = len(item.case.claims)
        overrides[item.case.case_id] = rated(
            item,
            correctness=data.draw(_LEVEL),
            completeness=tuple(data.draw(_COVER) for _ in range(claims)),
            faithfulness=data.draw(_LEVEL),
        )
        faithfulness = data.draw(_LEVEL) or Missing.JUDGE_FAILED
        if claims:
            judged[item.case.case_id] = AnswerJudgment(
                Decision.ANSWER,
                correctness=data.draw(_LEVEL) or Missing.JUDGE_FAILED,
                completeness=tuple(data.draw(st.booleans()) for _ in range(claims)),
                faithfulness=faithfulness,
            )
        else:
            judged[item.case.case_id] = AnswerJudgment(
                Decision.ANSWER, faithfulness=faithfulness
            )
    calibration = run_calibration(
        items,
        [ratings_of("reviewer-one", items, overrides)],
        a_run(items, judged),
    )
    for a in calibration.agreements:
        if a.agreement is not None:
            assert 0 <= a.agreement <= 1
            assert a.mean_difference is not None
            assert -2 <= a.mean_difference <= 2
        if a.kappa is not None:
            assert -1 <= a.kappa <= 1
    for d in calibration.disagreements:
        present = [v for v in d.values.values() if v is not None]
        assert len(set(present)) > 1
    text = report(calibration)
    assert TEXT not in text
    # Case IDs hold the label marker; the report names one only to show
    # where people and the judge disagree.
    assert (LABEL in text) == bool(calibration.disagreements)
```

### Частина 8: регресії зі змагального огляду

Кожен тест тут падав на першій версії модуля або падає, коли його виправлення скасовано (крок 11).

````python
# Regressions from the adversarial review.


def test_a_planted_link_never_redirects_a_write(tmp_path: Path) -> None:
    other = tmp_path / "reviewer-two.json"
    other.write_text("RATED", encoding="utf-8")
    # Links where the first version wrote fixed temporary names, and at the
    # sheet itself: each points at another rater's ratings.
    for name in ("reviewer-one.json.partial", "reviewer-one.md.partial"):
        (tmp_path / name).symlink_to(other)
    (tmp_path / "reviewer-one.md").symlink_to(other)
    make_sheet(tmp_path, "reviewer-one", some_items())
    assert other.read_text(encoding="utf-8") == "RATED"
    assert not (tmp_path / "reviewer-one.md").is_symlink()
    assert (tmp_path / "reviewer-one.json").stat().st_nlink == 1
    assert not list(tmp_path.glob(".calibration-*"))


def test_a_dangling_link_counts_as_existing_ratings(tmp_path: Path) -> None:
    (tmp_path / "reviewer-one.json").symlink_to(tmp_path / "moved.json")
    with pytest.raises(SheetExists):
        make_sheet(tmp_path, "reviewer-one", some_items())
    assert not (tmp_path / "moved.json").exists()
    assert not list(tmp_path.glob(".calibration-*"))


@pytest.mark.parametrize("part", ["question", "answer", "claim", "evidence"])
def test_a_rating_for_other_shown_text_is_stale(part: str) -> None:
    items = some_items()
    ratings = ratings_of("reviewer-one", items)
    item = items[0]
    case = item.case
    if part == "question":
        changed = dataclasses.replace(
            item, case=dataclasses.replace(case, question=f"Other {TEXT}?")
        )
    elif part == "answer":
        changed = dataclasses.replace(item, answer=f"Changed {TEXT}.")
    elif part == "claim":
        claims = (dataclasses.replace(case.claims[0], text=f"Other {TEXT}"),)
        changed = dataclasses.replace(
            item, case=dataclasses.replace(case, claims=claims + case.claims[1:])
        )
    else:
        changed = dataclasses.replace(item, evidence=(f"Other {TEXT}.",))
    items[0] = changed
    with pytest.raises(StaleRating, match="other text") as error:
        run_calibration(items, [ratings], a_run(items))
    assert TEXT not in str(error.value)


class LyingText(str):
    """Text that claims to equal anything."""

    __hash__ = str.__hash__

    def __eq__(self, other: object) -> bool:
        return True

    def __ne__(self, other: object) -> bool:
        return False


def _gone(value: object, name: str) -> object:
    object.__delattr__(value, name)
    return value


def test_hostile_ratings_raise_typed_errors() -> None:
    items = some_items()
    good = ratings_of("reviewer-one", items)
    first = key("reviewer-one", items[0].case.case_id)

    def with_item(value: object) -> Ratings:
        changed = dict(good.items)
        changed[first] = value  # type: ignore[assignment]
        return dataclasses.replace(good, items=changed)

    hostile: list[object] = [
        with_item(None),
        with_item(_gone(rated(items[0]), "faithfulness")),
        with_item(dataclasses.replace(rated(items[0]), claims=2.0)),  # type: ignore[arg-type]
        with_item(
            dataclasses.replace(rated(items[0]), shown_sha256=LyingText("0" * 64))
        ),
        _gone(ratings_of("reviewer-one", items), "items"),
        dataclasses.replace(good, items=MappingProxyType(Exploding())),  # type: ignore[arg-type]
        dataclasses.replace(good, items={1: rated(items[0])}),  # type: ignore[dict-item]
    ]
    with pytest.raises(InvalidRatings, match="must be a RatedItem"):
        run_calibration(items, [with_item(None)], a_run(items))
    for ratings in hostile:
        with pytest.raises(InvalidRatings):
            run_calibration(items, [ratings], a_run(items))  # type: ignore[list-item]


class Exploding(dict[str, RatedItem]):
    def items(self) -> object:  # type: ignore[override]
        raise RuntimeError("boom")

    def __iter__(self) -> object:  # type: ignore[override]
        raise RuntimeError("boom")


def test_a_hostile_judge_run_or_input_raises_typed_errors() -> None:
    items = some_items()
    ratings = [ratings_of("reviewer-one", items)]
    with pytest.raises(CalibrationMismatch):
        run_calibration(items, ratings, _gone(a_run(items), "judgments"))  # type: ignore[arg-type]
    run = a_run(items)
    lying = dict(run.answer_sha256)
    lying[items[0].case.case_id] = LyingText("0" * 64)
    with pytest.raises(StaleRating, match="another Answer"):
        run_calibration(items, ratings, dataclasses.replace(run, answer_sha256=lying))
    broken = list(items)
    broken[0] = _gone(dataclasses.replace(items[0]), "evidence")  # type: ignore[assignment]
    with pytest.raises(CalibrationError, match="gone"):
        run_calibration(broken, ratings, a_run(items))
    with pytest.raises(InvalidRatings, match="Path"):
        load_ratings("reviewer-one.json")  # type: ignore[arg-type]


def test_a_sheet_keeps_every_line_as_the_judge_read_it(tmp_path: Path) -> None:
    items = some_items()
    answer = f"One\u2028line {TEXT}\n\n\nend\n\n"
    items[0] = dataclasses.replace(items[0], answer=answer)
    make_sheet(tmp_path, "reviewer-one", items)
    text = (tmp_path / "reviewer-one.md").read_text(encoding="utf-8")
    assert "```text\n" + answer + "\n```" in text


def test_load_refuses_a_repeated_key_and_accepts_a_byte_order_mark(
    tmp_path: Path,
) -> None:
    path = _filled(tmp_path, some_items())
    raw = path.read_text(encoding="utf-8")
    path.write_text(raw.replace('{"format": 1,', '{"format": 1, "format": 1,', 1))
    with pytest.raises(InvalidRatings, match="unique keys"):
        load_ratings(path)
    path.write_bytes(b"\xef\xbb\xbf" + raw.encode("utf-8"))
    assert load_ratings(path).rater == "reviewer-one"


def test_a_failed_sheet_leaves_no_ratings_file(tmp_path: Path) -> None:
    # A folder where the sheet should go makes its rename fail.
    (tmp_path / "reviewer-one.md").mkdir()
    (tmp_path / "reviewer-one.md" / "kept").write_text("x", encoding="utf-8")
    with pytest.raises(CalibrationError, match="sheet cannot be written"):
        make_sheet(tmp_path, "reviewer-one", some_items())
    assert not (tmp_path / "reviewer-one.json").exists()
    assert not list(tmp_path.glob(".calibration-*"))
    # Once the folder is gone, a rerun writes both files.
    (tmp_path / "reviewer-one.md" / "kept").unlink()
    (tmp_path / "reviewer-one.md").rmdir()
    make_sheet(tmp_path, "reviewer-one", some_items())
    assert (tmp_path / "reviewer-one.md").is_file()


class BadPairs(Mapping[str, RatedItem]):
    """A mapping whose pairs are not pairs."""

    def __getitem__(self, key: str) -> RatedItem:
        raise KeyError(key)

    def __iter__(self) -> Iterator[str]:
        return iter(())

    def __len__(self) -> int:
        return 1

    def items(self) -> Any:  # type: ignore[override]
        return [("a", "b", "c"), 1]


def test_a_proxy_over_bad_pairs_raises_a_typed_error() -> None:
    items = some_items()
    good = ratings_of("reviewer-one", items)
    hostile = dataclasses.replace(good, items=MappingProxyType(BadPairs()))
    with pytest.raises(InvalidRatings, match="cannot be read"):
        run_calibration(items, [hostile], a_run(items))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("case_id", ["x"]),
        ("case_id", f"Not A Name | {TEXT}"),
        ("question_language", "en"),
        ("evidence_language", "uk"),
        ("answerability", "answerable"),
    ],
)
def test_a_case_changed_after_loading_raises_a_typed_error(
    field: str, value: object
) -> None:
    items = some_items()
    object.__setattr__(items[0].case, field, value)
    message = "case ID must be" if field == "case_id" else "label was changed"
    with pytest.raises(CalibrationError, match=message) as error:
        pick_items(items, count=MIN_ITEMS, seed="s")
    assert TEXT not in str(error.value)
````

**Перевірка.**

```bash
uv run pytest tests/test_evaluation_calibration.py -q
```

Очікувано: `67 passed`.

## Крок 10 — Задокументуйте калібрування

**У цьому кроці без програмування.**

Оновіть `docs/evaluation.md` у трьох місцях.

1. У «Human verification» замініть останнє речення «The calibration of 30–50 cases by a second bilingual reviewer is not built yet.» на:

```text
Calibrating the judge against blinded human ratings is described in "Judge calibration".
```

2. Наприкінці «Answer judge» замініть «until it is calibrated against blinded human ratings (M10-T10), its agreement with people is unknown.» на:

```text
its agreement with people is measured by "Judge calibration" below.
```

3. Після цього абзацу, перед «## Judge policy», додайте:

```markdown
### Judge calibration

`knowledge_service.evaluation_calibration` measures how often the judge agrees with people, and people with each other, on the same 30 to 50 Answers.

1. **Pick.** `pick_items` chooses the Answers with a fixed seed, taking turns over question language, evidence language, and answerability.
2. **Sheet.** `write_sheet` gives each rater `<rater>.json`, with every value set to `todo`, and `<rater>.md`, which shows each Answer as the judge read it: the Question, the Answer, the numbered expected claims, and the numbered Evidence texts. It shows no case ID, label, judge level, or other rater's value. Items are named by a key made with a secret the organiser keeps, so a key names no case. Both files are mode 0600 and belong in the Git-ignored `datasets/private/calibration/`. An existing ratings file is never overwritten.
3. **Rate.** The rater replaces each `todo` with a word of the rubric: correctness, one coverage per expected claim, and faithfulness; an item with no claims gets faithfulness only.
4. **Calibrate.** `calibrate` pairs every rater with every other rater and with the judge. For each dimension and for the slices `all`, `question-en`, `question-uk`, and `cross-language`, it reports the units compared and skipped, raw agreement, Cohen's kappa, and the mean difference in levels (the second rater minus the first; above 0 means the second is more lenient). `report` turns this into Markdown with every disagreement, naming case IDs and numbers only.

Rules a caller can rely on:

- A rating is bound to the SHA-256 of everything its rater was shown and to the rubric version and fingerprint. A changed Question, Answer, claim, Evidence text, or rubric raises `StaleRating`. A rubric change therefore needs a new `RUBRIC_VERSION` and new ratings.
- A judgment is bound to the SHA-256 of its Answer. The judge's run file binds the rest of its plan.
- A `todo` value or a judge's `Missing` is skipped and counted, never treated as agreement. A number that cannot be computed is None (`n/a`), never 0. Kappa is None when chance alone predicts full agreement, as when everyone gives one value.
- Errors and the report hold case IDs, item keys, rater names, and numbers, never text or a rater's note.

Kappa on 30 to 50 Answers is noisy: read it with its `compared` count, and do not treat a small difference between two pairs' kappas as a finding. The calibration commands, and a calibration on real Answers, come after the evaluation runner (M10-T11) produces Answers; the second bilingual reviewer's ratings are still to be collected.
```

**Перевірка.** `make docs-check` проходить.

## Крок 11 — Запустіть перевірки, навмисно зламайте код, запишіть докази

**Крок із програмуванням** лише якщо перевірка не проходить; інакше нового коду немає.

1. Запустіть кожну перевірку:

```bash
make format-check
make lint
make typecheck
make test-unit
make docs-check
git diff --check
make hooks
```

2. Зламайте код навмисно, по одній зміні за раз, запустіть названий тест і переконайтеся, що він падає. Потім скасуйте зміну. На цей час вимкніть байткод (`PYTHONDONTWRITEBYTECODE=1`), щоб зміна того самого розміру в межах однієї секунди не підхопила старий скомпільований файл.

| Зміна в `evaluation_calibration.py` | Тест, що має впасти |
|---|---|
| `partials[1].replace(sheet)` → `sheet.write_text(text, encoding="utf-8")` | `test_a_planted_link_never_redirects_a_write` |
| `os.link(partials[0], ratings, follow_symlinks=False)` → `partials[0].replace(ratings)` | `test_a_sheet_never_overwrites_ratings` |
| Перевірка прив'язки: прибрати `rated.shown_sha256 != item.shown_sha256 or` | `test_a_rating_for_other_shown_text_is_stale` (4 випадки) |
| `hmac.new(secret, message, hashlib.sha256)` → `hashlib.sha256(message)` | `test_an_item_key_needs_the_secret_and_differs_per_rater` |
| Прибрати перевірку `type(rated) is not RatedItem` | `test_hostile_ratings_raise_typed_errors` |
| Прибрати `type(shown) is not str or` | `test_hostile_ratings_raise_typed_errors` |
| Прибрати `type(judged_answer) is not str or` | `test_a_hostile_judge_run_or_input_raises_typed_errors` |
| Прибрати перевірку `isinstance(path, Path)` у `load_ratings` | `test_a_hostile_judge_run_or_input_raises_typed_errors` |
| `text.split("\n")` → `text.splitlines()` у `_fenced` | `test_a_sheet_keeps_every_line_as_the_judge_read_it` |
| Прибрати `object_pairs_hook=_unique_keys,` | `test_load_refuses_a_repeated_key_and_accepts_a_byte_order_mark` |
| `"utf-8-sig"` → `"utf-8"` | `test_load_refuses_a_repeated_key_and_accepts_a_byte_order_mark` |
| `kappa = None if chance == 1 else ...` → `kappa = observed` | `test_a_judge_that_always_says_full_agrees_often_but_kappa_is_zero` |
| Рахувати пропущену одиницю як `(a or 0, b or 0)` замість `skipped += 1` | `test_unrated_and_missing_units_are_skipped_and_counted` |
| `_fenced(item.case.question)` → `_fenced(item.case.case_id + item.case.question)` | `test_a_sheet_is_blinded_private_and_all_todo` |
| Замінити `if ratings.lstat().st_ino == linked: ratings.unlink()` на `pass` | `test_a_failed_sheet_leaves_no_ratings_file` |
| Розпаковувати пари поза `try`: `pairs = list(cast(Mapping[object, object], items).items())` | `test_a_proxy_over_bad_pairs_raises_a_typed_error` |
| Перевірка ID кейсу: `if type(case_id) is not str or not _NAME.fullmatch(case_id):` → `if False:` | `test_a_case_changed_after_loading_raises_a_typed_error` (2 випадки) |
| Перевірка міток: `type(cast(object, case.question_language)) is not Language` → `False` | `test_a_case_changed_after_loading_raises_a_typed_error` |

3. Створіть звіт калібрування на тестових даних, щоб побачити, як виглядатиме справжній. Ця команда друкує звіт для 30 тестових Відповідей, де ви ставите `partial` десятьом, а суддя каже `full`:

```bash
PYTHONPATH=src:tests .venv/bin/python -c "
from test_evaluation_calibration import *
items = [an_item(n) for n in range(30)]
over = {i.case.case_id: rated(i, correctness=Level.PARTIAL) for i in items[:10]}
print(report(run_calibration(items, [ratings_of('reviewer-one', items, over)], a_run(items))))
" | head -30
```

Знайдіть рядок `| reviewer-one | judge | correctness | all | 30 | 0 | 0.667 | 0.000 | 0.333 |`.

4. Напишіть `docs/evidence/M10-T10-calibrate-judge-against-humans.md`. Додайте: результати перевірок, таблицю навмисних поломок із «caught» у кожному рядку, рядок згоди зі звіту на тестових даних вище і розділ «Deferred», який прямо каже:

```text
Deferred: the real calibration needs Answers from M10-T11 and a second bilingual
reviewer. After M10-T11: pick 30-50 Answers from the private Confluence run with
pick_items, write one sheet per rater into datasets/private/calibration/ with a
secret kept outside that folder, collect both raters' files, run calibrate, and
commit only the report's numbers and case IDs. Record there: every disagreement
read and explained, any rubric change (new RUBRIC_VERSION, ratings redone), and
the remaining bias (language slices, reviewer one knew the cases from M10-T05).
```

**Перевірка.** Кожна перевірка проходить, кожен рядок таблиці поломок спіймано, а файл доказів не називає жодного Питання, Відповіді, твердження чи тексту Доказів.

## Контрольний список завершення

- [ ] `src/knowledge_service/evaluation_calibration.py` існує, а format, lint і Pyright чисті.
- [ ] `tests/test_evaluation_calibration.py` проходить: 67 тестів.
- [ ] Аркуш показує лише Питання, Відповідь, твердження й Докази; ключам потрібен секрет.
- [ ] Змінене Питання, Відповідь, твердження, Докази чи рубрика дають `StaleRating`.
- [ ] Приклад із блоку 5 дає згоду 0.667, каппу 0, середню різницю +0.333.
- [ ] Наявний файл оцінок ніколи не перезаписується, а підкладене посилання нічого не перенаправляє.
- [ ] `docs/evaluation.md` має розділ «Judge calibration», а `make docs-check` проходить.
- [ ] Кожна перевірка проходить, і всі 18 навмисних поломок спіймано.
- [ ] Файл доказів записує результати й розділ «Deferred».
- [ ] Ви відповіли на питання для роздумів своїми словами.

Коли закінчите, поділіться реалізацією чи будь-якою помилкою, і я її перегляну.

## Питання для роздумів

1. Припустімо, ви закінчили оцінювати в понеділок, а у вівторок система отримала новий промпт і дала іншу Відповідь на один кейс. Що `calibrate` робить із вашою понеділковою оцінкою для цього кейсу і чому це краще, ніж її використати?
2. Суддя каже `full` кожній Відповіді, і 80% Відповідей справді повні. Його сира згода з вами висока. Що каже каппа про такого суддю і що це говорить про довіру до сирої згоди?
3. Ви зупинилися на півдорозі й залишили 15 оцінок як `todo`. Як ці 15 одиниць з'являються у звіті і чому, якби їх рахували як `none`, картина про суддю була б хибною?
4. Навіщо ключу елемента секрет? Опишіть, що міг би зробити хтось, маючи лише ID кейсів, якби ключ був простим хешем.
5. Рецензент один — це ви, і ви самі перевіряли ці кейси в M10-T05. Як це могло б зробити ваші оцінки більш чи менш схожими на оцінки судді, ніж оцінки незнайомої людини? Де у звіті ви це згадаєте?
6. Який результат справжнього калібрування показав би, що цей дизайн неправильний? Наприклад: двоє людей розходяться між собою так само сильно, як кожен із них розходиться із суддею. Що б ви змінили першим: суддю, рубрику чи спосіб вибору елементів?
