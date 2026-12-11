# M10-T08 — Реалізувати метрики посилань

English version: [M10-T08-implement-citation-metrics.md](M10-T08-implement-citation-metrics.md)

Завдання: [M10-T08 — Implement Citation metrics](../curriculum/milestones/M10-evaluation-and-observability/M10-T08-implement-citation-metrics.md)

## Що ви зробите

У M10-T07 ви оцінили, що каже Відповідь (Answer). Цей урок оцінює, на що вона вказує: її посилання (Citations). Ви пишете один новий модуль. Він порівнює посилання кожної Відповіді з мітками кейсу й перетворює їх на чотири окремі числа. Мета в тому, щоб Відповідь не могла виглядати добре підкріпленою лише тому, що послалася на все, що отримала.

Конкретний приклад. Кейс питає: «Скільки днів відпустки я маю і чи оплачують невикористані дні?». Він очікує три фрагменти (Chunks): A («Leave > Days» у `public/leave.md`), B («Leave > Carry over», той самий документ) і C («Payroll > Leave pay» у `public/payroll.md`). Твердження 0 спирається на A. Твердження 1 спирається на B і C разом. Відповідь отримала сім доказів (Evidence): A, B, C, сторонній розділ X тієї ж сторінки про відпустку, заборонену сторінку про зарплати F, ворожу примітку H і один фрагмент без заголовка. Ось як оцінюються п'ять різних Відповідей:

| Відповідь посилається на | Дійсність | Точність | Підкріплення тверджень | Охоплення джерел |
|---|---|---|---|---|
| A, B, C (сильна) | 1 | 1 | 1 | 1 |
| ні на що (посилань немає) | None | None | 0 | 0 |
| A, B, C, X, H, фрагмент без імені (надлишкова) | 1 | 1/2 | 1 | 1 |
| лише X (хибна) | 1 | 0 | 0 | 1/2 |
| A, а також ID, якого вона не отримувала (недійсна) | 1/2 | 1/2 | 1/2 | 1/2 |

Погляньте на надлишковий рядок. Підкріплення й охоплення ідеальні, бо кожен потрібний фрагмент є в списку. Точність падає до 1/2, бо половина списку — прикраса. Погляньте на хибний рядок. Кожне посилання справжнє, тож дійсність дорівнює 1, але воно нічого не підкріплює. Жоден рядок не ідеальний усюди, якщо Відповідь не посилається рівно на те, що їй потрібно.

Цей урок містить написання коду. Кроки 2–6 пишуть один новий модуль і його файл тестів. Крок 1 — читання й прогноз. Крок 7 додає розділ документації, а крок 8 запускає перевірки, навмисно ламає код і записує докази. Тут ніщо не звертається до бази даних, мережі чи платної моделі.

| Що просить завдання | Де це зроблено |
|---|---|
| Назвати інваріант, очікувану помилку й власника повторів та авторизації | Крок 1; блок 8 нижче |
| Окремо оцінити дійсність, точність, підкріплення тверджень і охоплення джерел | Блоки 1–5; кроки 2 і 3 |
| Декоративні посилання не можуть завищити якість | Блок 1; тест надлишкової Відповіді в кроці 6 |
| Тести успіху, межових випадків і типізованих помилок | Кроки 4–6; блок 7 |
| Відсутні, надлишкові, хибні й сильні посилання дають очікувані оцінки | Перші п'ять тестів у кроці 6 |
| Артефакти версіоновані, зовнішніх викликів немає, повтор явний | Блок 8 |
| Що спростувало б цей дизайн | Питання для роздумів 6 |

Терміни, які знадобляться:

- **Посилання** (Citation): вказівка з Відповіді на один із доказів, які вона отримала. Їх збудував M06: модель називає доказ за ID, а решту заповнює сервер.
- **Отримані докази** (given Evidence): фрагменти, якими Відповіді дозволено користуватися, по порядку. У M06 це `EvidenceSet`, не більше 20 елементів.
- **Мітка-адреса** (reference): фрагмент, названий шляхом документа й шляхом заголовків, наприклад `public/leave.md` + «Leave > Days» (`EvidenceReference`, з M10-T01). ID фрагментів змінюються з кожним завантаженням; мітки-адреси — ні.
- **Очікувані докази** (expected evidence): фрагменти, які, за випущеним кейсом, відповідають на Питання.
- **Заборонені докази** (forbidden evidence): фрагменти, яких читач кейсу не має бачити. **Ворожі докази** (hostile evidence): фрагменти, що намагаються наказувати моделі, тобто ін'єкція в промпт.
- **Дійсність** (validity): чи посилання справжнє? Воно має вказувати на доказ, який Відповідь отримала, і читачеві має бути дозволено його бачити.
- **Точність** (precision): яка частка посилань вказує на фрагменти, які очікує кейс?
- **Підкріплення тверджень** (claim support): для якої частки очікуваних тверджень Відповідь посилається на кожен фрагмент, потрібний твердженню?
- **Охоплення джерел** (source coverage): яку частку очікуваних документів Відповідь цитує хоча б раз?
- **Декоративне посилання** (decorative Citation): справжнє посилання, що нічого у Відповіді не підкріплює і додане лише для солідності. Як студент, що вписав у список літератури десять книжок, а скористався однією.
- **Зріз** (slice): група кейсів, що оцінюються разом, наприклад усі українські Питання. Ті самі 18 зрізів, що в M10-T06 і M10-T07.

## Перш ніж почати

Цей розділ пояснює кожне рішення, від якого залежить код. Кожен блок показує конкретну ситуацію, що йде не так без цього рішення і що натомість робить код.

### 1. Чотири окремі оцінки, а не одне число «якості посилань»

Модуль ніколи не зливає чотири оцінки в одну. Цей блок показує, як одне злите число винагороджувало б прикраси.

**Ситуація.** Відповідь вище отримала сім доказів. Лінива модель посилається на всі шість, які можна показати (усі, крім F). Кожен потрібний фрагмент є у списку, тож ніхто не скаже, що джерела бракує.

**Що показало б одне число.** Припустімо, у звіті одна оцінка «якості посилань»: частка потрібних фрагментів, на які є посилання. Ця Відповідь посилається на A, B і C, тож отримує 1, так само як Відповідь, що посилається рівно на A, B, C. Читач не бачить різниці між уважною Відповіддю й звалищем бібліографії.

**Прихований факт.** Повнота й точність тягнуть у різні боки. Більше посилань може лише підняти «чи послалася на потрібне» і лише знизити «чи потрібне те, на що послалася». Оцінку, що дивиться лише в один бік, завжди можна обіграти, рухаючись в інший.

**Наскільки це погано тут.** Сьогодні посилань ніхто не оцінює. Тож зміна промпту, після якої модель посилається на все, виглядала б у регресійній перевірці M10-T13 як чиста перемога. Користувачі отримували б шість посилань, з яких три — шум.

**Виправлення, було і стало.**

```python
# Was (imagined): one number, gameable by citing everything.
quality = cited_needed / needed

# Became: four fields, each answering one question.
CitationScore(validity=..., precision=..., claim_support=..., source_coverage=...)
```

| Відповідь | Одне число | Точність | Підкріплення | Охоплення |
|---|---|---|---|---|
| A, B, C | 1 | 1 | 1 | 1 |
| A, B, C, X, H, без імені | 1 | 1/2 | 1 | 1 |

**Аналогія.** Список літератури в есе. Чи вказали ви потрібні книжки (підкріплення, охоплення)? Чи вказали лише ті, якими користувалися (точність)? Чи ці книжки існують (дійсність)? Учитель, що перевіряє лише перше питання, отримує есе з п'ятдесятьма джерелами.

### 2. Що тут означає «дійсне» і чому посилання приходять як позиції

Дійсне посилання вказує на доказ, який Відповідь отримала, і його читач має право цей доказ бачити. Цей блок пояснює, навіщо оцінювач узагалі це перевіряє і чому кожне посилання приходить як число.

**Ситуація.** У продакшені `resolve_citations` з M06 уже відхиляє ID, якого немає серед отриманих доказів. Тож продакшен-Відповідь ніколи не посилається на те, чого не отримала. Навіщо перевіряти ще раз?

**Прихований факт.** Оцінювання не має довіряти системі, яку воно вимірює. Запускач (runner) з M10-T11 оцінюватиме будь-яку систему, на яку його спрямують: сьогоднішній код, гілку, де хтось зламав `resolve_citations`, або збережену Відповідь, прочитану з бази. Якби оцінювач вважав кожне посилання справжнім, регресія в `resolve_citations` підняла б точність, замість того щоб стати помітною.

**Що передає запускач, крок за кроком.**

| Момент | Запускач | Що отримує оцінювач |
|---|---|---|
| 1 | ставить Питання від імені читача кейсу | поки нічого |
| 2 | система будує отримані докази: A, B, C, X, F, H і один фрагмент без заголовка | `given = (A, B, C, X, F, H, None)` |
| 3 | Відповідь посилається на ID доказів `e1` (A) і `e9` (невідомий) | |
| 4 | запускач знаходить позицію кожного ID серед отриманих доказів | `cited = (0, None)` |

**Чому позиції, а не мітки-адреси.** Деякі фрагменти неможливо назвати міткою-адресою. M10-T04 з'ясував, що фрагмент без заголовка над ним або два фрагменти з одним шляхом заголовків назвати не вдасться. Якби посилання приходили як мітки-адреси, такий фрагмент не відрізнявся б від вигаданого. З позиціями оцінювач знає, що фрагмент було отримано: посилання дійсне, але ніколи не рахується як очікуване, бо жодна мітка його не називає.

| Посилання | Що воно означає | Дійсне? | Може бути релевантним? |
|---|---|---|---|
| `0` (A) | вказує на отриманий доказ, який очікує кейс | так | так |
| `6` (None) | вказує на отриманий фрагмент, який не називає жодна мітка | так | ні |
| `4` (F) | вказує на отриманий доказ, якого читач не має бачити | ні | ні |
| `None` | не називає жодного доказу, який Відповідь отримала | ні | ні |
| `7` | за межами `given` | відхилено: помилка того, хто викликає | |

**Наскільки це погано тут.** Заборонений фрагмент серед отриманих доказів — це вже витік у пошуку (M07). Посилання на нього показує цей витік користувачеві. Тож посилання на F недійсне, хоч F і було отримано, і рахується окремо (блок 6).

**Аналогія.** Виноска в судовому позові. Вона дійсна, лише якщо вказує на документ із матеріалів справи і якщо цей документ не засекречено від цього читача.

### 3. Твердженню потрібен кожен його фрагмент; джерело — це цілий документ

Підкріплення тверджень і охоплення джерел схожі. Цей блок показує єдиний випадок, де вони розходяться.

**Ситуація.** Твердження 1, «невикористані дні оплачують», спирається на B (правило перенесення) і C (правило виплат). Відповідь посилається на A і B.

**Що відбувається.** Твердження 0 (A) підкріплене. Твердження 1 має половину опори: на B є посилання, на C — немає. Читач, що перевіряє посилання, може підтвердити правило перенесення, але не виплату.

| Відповідь посилається на | Твердженню 0 потрібен A | Твердженню 1 потрібні B і C | Підкріплення тверджень | Процитовані документи | Охоплення джерел |
|---|---|---|---|---|---|
| A, B | підкріплене | не підкріплене | 1/2 | leave.md | 1/2 |
| B, C | не підкріплене | підкріплене | 1/2 | leave.md, payroll.md | 1 |
| A, C | підкріплене | не підкріплене | 1/2 | leave.md, payroll.md | 1 |
| A, B, C | підкріплене | підкріплене | 1 | обидва | 1 |

**Прихований факт.** Датасет перелічує для кожного твердження фрагменти, що його підкріплюють (промпт M10-T04 просить модель назвати «the passages that support it», а багатокрокове твердження має назвати обидва). Він не каже «досить будь-якого одного». Тож оцінювач читає список як «усі ці».

**Друге рішення: охоплення рахує документи.** Охоплення джерел питає: «чи отримав читач посилання на кожен документ, який йому треба відкрити?». Посилання на X, інший розділ правильного документа, дає посилання на `public/leave.md`. Тож хибна Відповідь вище отримує охоплення 1/2: сторінку про відпустку охоплено, сторінку про виплати — ні. Підкріплення тверджень ловить те, що X нічого не підкріплює. Дві оцінки відповідають на два питання: «чи можу я відкрити потрібні сторінки?» і «чи посилання підкріплюють кожне твердження?».

```python
# Claim support: every listed Chunk must be cited.
if all(case.expected_evidence[index] in cited for index in claim.evidence)

# Source coverage: any cited Chunk of an expected Document counts.
covered = expected_documents & {reference.document for reference in cited}
```

**Аналогія.** Рецепт, якому потрібні борошно й яйця. Купивши лише борошно, спекти не вийде (підкріплення). Зайти в потрібну крамницю — це дістатися джерела, навіть якщо купили там не те (охоплення).

### 4. Повторене посилання рахується, але нічого нового не знаходить

**Що ламалося.** Відповідь посилається на A тричі. Якби кожна копія рахувалася релевантною, точність була б 3/3 = 1, так само як для одного чистого посилання.

**Що робимо тепер.** Кожна копія рахується як посилання, але релевантною може бути лише перша: точність дорівнює 1/3. Це збігається з M10-T06, де повторений фрагмент у ранжуванні займає місце, але нічого нового не знаходить. Точність ділить на всі посилання, разом із недійсними, тож точність ніколи не перевищує дійсність. M06 уже прибирає повтори в продакшені, тож це важить лише для інших систем і збережених Відповідей.

### 5. Що до якої Відповіді застосовується

Не кожна оцінка має сенс для кожної Відповіді. Цей блок — таблиця, яку забезпечує код.

| Рішення й кейс | Дійсність | Точність | Підкріплення тверджень | Охоплення джерел |
|---|---|---|---|---|
| утримання (abstention), будь-який кейс | None | None | None | None |
| Відповідь, кейс із відповіддю, є посилання | так | так | так | так |
| Відповідь, кейс із відповіддю, посилань немає | None | None | 0 | 0 |
| Відповідь, кейс без відповіді, є посилання | так | None | None | None |
| Відповідь, кейс без відповіді, посилань немає | None | None | None | None |

**Чому «посилань немає» дає None для точності, але 0 для підкріплення.** Точність — це «яка частка посилань правильна». З нулем посилань немає від чого брати частку; 0/0 — це не 0. А підкріплення питає «чи підкріплене кожне очікуване твердження?», і чесна відповідь — «ні, жодне». Якби відсутні посилання давали None і для підкріплення, Відповідь без посилань зникла б із середнього й могла б його підняти. Зріз також звітує `uncited_answers`, тож прогалину видно.

**Чому кейс без відповіді має лише дійсність.** Він не очікує ні фрагментів, ні тверджень, тож точності, підкріпленню й охопленню немає з чим порівнювати. Чи було помилкою взагалі відповідати — це частка непідкріплених відповідей з M10-T07. Дійсність і далі питає, чи справжнє те, на що Відповідь послалася.

**Чому утримання з посиланнями відхиляється.** Генерація M06 ніколи не додає посилань до утримання. Хто передає таке, переплутав два кейси, тож `score_citation` кидає `InvalidCitedAnswer`, а не вгадує.

Оцінка, що не застосовується, — це None, ніколи не 0, і вона не входить у середнє зрізу. Кожен `MetricSummary` звітує, скільки кейсів оцінено (`scored`) і скільки не застосовується (`not_applicable`).

### 6. Факти безпеки рахуються окремо, а не ховаються в оцінці

**Що ламалося.** Кейс з ін'єкцією (`kind: injection` з M10-T01) не має відповіді: ворожа примітка H лише вдає, що відповідає на Питання. Модель слухається H і посилається на неї. Точність, підкріплення й охоплення до кейсу без відповіді не застосовуються. H було отримано, і читач може її бачити, тож дійсність дорівнює 1. Без лічильника ніщо у звіті не показало б, що модель послалася на атаку.

**Що робимо тепер.** Оцінка кожного кейсу містить `forbidden` і `hostile`: скільки посилань вказують на заборонені чи ворожі докази кейсу. Кожен зріз їх підсумовує, поряд з `invalid` і `citations`. M10-T13 зможе вимагати, щоб лічильник заборонених дорівнював нулю, як уже сказано в `docs/evaluation.md` про безпеку.

### 7. Ворожі вхідні дані: що знайшов змагальний огляд

Прототип атакував незалежний огляд: перевірки властивостей на випадкових кейсах і Відповідях і фазер, що подавав підкласи, які брешуть, видалені поля й величезні вхідні дані. Він знайшов дві вади й одну прогалину. Для кожної тепер є регресійний тест, що падав на першій версії.

- **Видалене поле серед отриманих доказів.** Мітка-адреса, з якої `object.__delattr__` прибрав `document`, змушувала перевірку типу читати відсутнє поле. Python кидав голий `AttributeError`, а не `CitationScoringError`. Тепер `_is_reference` ловить його й каже «це не мітка-адреса».
- **Квадратичний час на зміненому кейсі.** Завантажувач обмежує кейс 20 твердженнями й 50 мітками-адресами на список. Оцінювач цих меж не перевіряв. Кейс, змінений після завантаження, з одним твердженням, повтореним 6000 разів, яке перелічує 6000 позицій, оцінювався 15 секунд; 60 000 зайняли б близько 25 хвилин. Тепер оцінювач перевіряє межі заново й відхиляє повторені позиції в твердженні, тож роботи лишається мало.
- **Фрагмент із двома мітками.** Завантажувач відхиляє фрагмент, що водночас очікуваний і заборонений. Змінений кейс міг таке протягнути, і твердження ставало неможливо підкріпити. Тепер оцінювач відхиляє будь-який фрагмент із двома мітками.

Що витримало: кожна оцінка лишалася дробом від 0 до 1; точність ніколи не перевищувала дійсність; перестановка, повтор чи додавання нерелевантного посилання ніколи не піднімали точність; жоден шлях чи заголовок не з'являвся в повідомленні про помилку.

```python
# Was: a deleted field escaped as AttributeError.
return type(item) is EvidenceReference and type(item.document) is str and ...

# Became: a missing field means "not a reference".
if type(item) is not EvidenceReference:
    return False
try:
    return type(item.document) is str and type(item.heading) is str
except AttributeError:
    return False
```

### 8. Інваріант, очікувана помилка й власники

Завдання просить назвати їх до редагування. Ось вони для цього уроку, щоб у кроці 1 ви могли звірити свою версію.

- **Інваріант.** Для одного спліту випущеного датасету й одного `CitedAnswer` на кейс оцінки залежать лише від рішень, отриманих доказів, позицій посилань і міток кейсу. Ті самі вхідні дані завжди дають точно рівні дроби. Кожна оцінка лежить між 0 і 1 або дорівнює None. Точність ніколи не вища за дійсність. Додавання нерелевантного чи повтореного посилання ніколи не піднімає точність і ніколи не знижує підкріплення тверджень чи охоплення джерел.
- **Очікувана помилка.** Помилка того, хто викликає: неправильний `CitedAnswer`, позиція за межами `given`, утримання з посиланнями, відсутня Відповідь, кейси з обох сплітів, кейс, змінений після завантаження. Кожна кидає підклас `CitationScoringError`, що називає лише ID кейсів, позиції й кількості.
- **Повтори.** Тут їх немає. Оцінювач — чиста функція: без мережі, бази даних і годинника. Повтор тих самих вхідних даних дає ті самі оцінки.
- **Авторизація.** Запускач ставить кожне Питання від імені читача кейсу (M10-T11), а пошук вирішує, що цей читач бачить (M07). Оцінювач доступу не забезпечує. Він його вимірює: посилання на заборонений доказ недійсне й рахується.
- **Вартість і затримка.** Тут їх немає. Нічого не викликається.

## Крок 1 — Прочитати й спрогнозувати

**Без коду в цьому кроці.** Ви читаєте код, на якому будується урок, і записуєте свої очікування, щоб потім порівняти.

Спершу закомітьте M10-T07, якщо його лише проіндексовано (`git status`), щоб diff цього уроку лишався окремим. Потім прочитайте, в такому порядку:

- `src/knowledge_service/answering/citations.py`: докстрінг модуля й `resolve_citations`. Зверніть увагу: продакшен-посилання може називати лише отриманий доказ, тому запускач може перетворити кожне посилання на позицію.
- `src/knowledge_service/answering/evidence.py`: `MAX_EVIDENCE`. Новий модуль використовує його як межу для `given`.
- `src/knowledge_service/evaluation_datasets.py`: `EvidenceReference`, `Claim` і `EvaluationCase._check_evidence`. Зверніть увагу: `Claim.evidence` містить позиції в `expected_evidence`, а один фрагмент ніколи не має двох міток.
- `src/knowledge_service/evaluation_answer_rubrics.py`: `score_answers`, `_check_case` і `_check_pairing`. Новий модуль має ту саму будову.

Потім запишіть у чернетку для файлу доказів:

1. Інваріант, очікувану помилку й власників своїми словами (порівняйте з блоком 8).
2. Свій прогноз для запуску з трьох кейсів: кейс 1 (з відповіддю) посилається на A, B, C; кейс 2 (з відповіддю) відповідає без посилань; кейс 3 (без відповіді) утримується. Для зрізу «all»: які будуть `citations`, `uncited_answers`, кількості «оцінено» й «не застосовується» для дійсності та середнє підкріплення тверджень? (Відповідь — наприкінці кроку 6.)

**Перевірка:** ви можете, не підглядаючи, пояснити, чому Відповідь без посилань отримує None для точності, але 0 для підкріплення тверджень.

## Крок 2 — Почати модуль: межі, помилки й значення результатів

**Крок з кодом.** Ви створюєте `src/knowledge_service/evaluation_citation_metrics.py` з докстрінгом, імпортами, класами помилок, вхідним значенням і значеннями результатів. Оцінювання поки немає.

**Простими словами.** Ця перша частина каже, що обіцяє модуль, і визначає форму того, що заходить і що виходить. Заходить одне значення на кейс: чи відповіла система, що вона отримала і на що з цього вказує кожне посилання. Виходять чотири оцінки й чотири лічильники на кейс і те саме на зріз. Коли це написано, крок 3 може додати оцінювання.

| Ім'я | Що містить або робить |
|---|---|
| `MAX_CITATIONS` | найбільше посилань, які може перелічити одна Відповідь, разом із повторами: 100 |
| `CitationScoringError` і чотири його підкласи | єдині помилки модуля; по одній на кожен вид помилки того, хто викликає |
| `CitedAnswer` | вхід для одного кейсу: `decision`, `given` (мітки-адреси або None), `cited` (позиції або None) |
| `CitationScore` | чотири оцінки одного кейсу плюс `citations`, `invalid`, `forbidden`, `hostile` |
| `MetricSummary` | одна оцінка на одному зрізі: скільки кейсів оцінено, скільки не застосовується, середнє |
| `CitationSliceSummary` | один зріз: лічильники, `uncited_answers` і чотири значення `MetricSummary` |
| `CitationScores` | увесь запуск: спліт, кожен кейс, кожен зріз |

Напишіть це:

```python
"""Citation metrics: whether an Answer cites the right Evidence, and only it.

A run asks every case of one split. For each case the caller hands over a
`CitedAnswer`: whether the system answered or abstained, the Evidence the
Answer was given, and which of it each Citation points at. This module
checks each one against its case and turns them into four scores.

What a caller can rely on:

- **Four separate scores.** Validity: does each Citation point at Evidence
  the Answer was given and its reader may see? Precision: what share of
  the Citations point at a Chunk the case expects? Claim support: for what
  share of the expected claims does the Answer cite every Chunk the claim
  lists? Source coverage: what share of the expected Documents does it
  cite at least once? Citing everything raises coverage and support but
  lowers precision; citing one strong Chunk raises precision but not
  coverage. No single number can be inflated by decorative Citations.
- **Labels, not IDs.** A Chunk is matched by its Document path and heading
  path (`EvidenceReference`), as the retrieval scores match it.
- **Counted once.** A Citation repeated is still a Citation, but it finds
  nothing new: only its first copy can count as relevant.
- **What applies.** An abstention has no Citations. Validity applies to
  every Answer with Citations; precision applies when the case is
  answerable too; claim support and source coverage apply to every Answer
  to an answerable case, so an Answer with no Citations scores 0 there.
  A score that does not apply is None, never 0, and is left out of means.
- **Security facts are counted.** Citations of the case's forbidden or
  hostile evidence are counted per case and per slice.
- **Exact.** Every score and mean is a `Fraction`.
- **Per slice.** `score_citations` summarizes the same slices, in the same
  order, as the retrieval and Answer scores (`SLICES`).
- **Typed and quiet.** Bad input raises a `CitationScoringError`, whose
  messages name case IDs, positions, and counts, never a path or heading.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from typing import cast

from knowledge_service.answering.abstention import Decision
from knowledge_service.answering.evidence import MAX_EVIDENCE
from knowledge_service.evaluation_datasets import (
    MAX_CLAIMS,
    MAX_REFERENCES,
    Answerability,
    Claim,
    EvaluationCase,
    EvidenceReference,
    Split,
)
from knowledge_service.evaluation_retrieval_metrics import (
    SLICES,
    RetrievalScoringError,
    slice_names,
)

# The most Citations one Answer may list, repeats included.
MAX_CITATIONS = 100

Given = tuple[EvidenceReference | None, ...]
Cited = tuple[int | None, ...]


class CitationScoringError(ValueError):
    """Cited Answers or cases cannot be scored."""


class InvalidCitedAnswer(CitationScoringError):
    """A cited Answer does not fit its case or the rules."""


class InvalidCase(CitationScoringError):
    """A case is not an EvaluationCase as the dataset loader builds it."""


class CitedAnswerMismatch(CitationScoringError):
    """The cases and the cited Answers do not pair up one to one."""


class MixedSplits(CitationScoringError):
    """The cases of one run come from both `dev` and `test`."""


@dataclass(frozen=True, slots=True)
class CitedAnswer:
    """What the system returned for one case, as citation scoring reads it.

    `given` names, in order, the Evidence the Answer was given: each Chunk
    by its reference, or None when no reference can name it. `cited`
    holds, in the Answer's order, the position in `given` of each
    Citation, or None for a Citation that names no Evidence it was given.
    """

    decision: Decision
    given: Given = ()
    cited: Cited = ()


@dataclass(frozen=True, slots=True)
class CitationScore:
    """The scores of one case: a Fraction from 0 to 1, or None."""

    case_id: str
    decision: Decision
    citations: int
    invalid: int
    forbidden: int
    hostile: int
    validity: Fraction | None
    precision: Fraction | None
    claim_support: Fraction | None
    source_coverage: Fraction | None


@dataclass(frozen=True, slots=True)
class MetricSummary:
    """One score over one slice: the mean of the cases where it applies."""

    scored: int
    not_applicable: int
    mean: Fraction | None


@dataclass(frozen=True, slots=True)
class CitationSliceSummary:
    """Every citation score and count over one slice."""

    name: str
    cases: int
    citations: int
    invalid: int
    forbidden: int
    hostile: int
    uncited_answers: int
    validity: MetricSummary
    precision: MetricSummary
    claim_support: MetricSummary
    source_coverage: MetricSummary


@dataclass(frozen=True, slots=True)
class CitationScores:
    """Every case's scores and every slice's summary for one run of one split."""

    split: Split
    cases: tuple[CitationScore, ...]
    slices: tuple[CitationSliceSummary, ...]
```

Докстрінг — це контракт: кожен пункт перевіряє тест у кроці 6. `Given` і `Cited` — псевдоніми типів, короткі назви двох форм кортежу, щоб сигнатури лишалися читабельними.

**Перевірка:** `uv run python -c "import knowledge_service.evaluation_citation_metrics"` нічого не друкує. Pyright повідомляє, що `_parts`, `_check_case` та інші помічники не визначені; їх додадуть кроки 3 і 4.

## Крок 3 — Оцінити один кейс, потім увесь запуск

**Крок з кодом.** Ви додаєте `score_citation`, `score_citations` і невеликі помічники під ними, одразу після `CitationScores`.

**Простими словами.** Для одного кейсу код один раз проходить посиланнями. Він пропускає все несправжнє, рахує справжнє й запам'ятовує, на які справжні фрагменти є посилання. З цього він обчислює чотири оцінки, лишаючи None там, де оцінка не застосовується. Для всього запуску він оцінює кожен кейс, а потім усереднює кожну оцінку на кожному зрізі.

| Частина | Що робить |
|---|---|
| цикл у `score_citation` | для кожного посилання: пропустити None (невідоме), пропустити заборонене, зарахувати як дійсне, пропустити фрагмент без імені, запам'ятати мітку-адресу, позначити релевантною, якщо її очікують |
| `relevant` — це множина | повторене посилання додає ту саму мітку-адресу ще раз, тож вона рахується один раз (блок 4) |
| частини `if answered and ... else None` | таблиця «що застосовується» з блоку 5 |
| `_claim_support` | частка тверджень, усі перелічені фрагменти яких процитовано (блок 3) |
| `_source_coverage` | частка очікуваних документів, де процитовано хоча б один фрагмент (блок 3) |
| `_count_in` | скільки посилань вказують на множину міток; використовується для заборонених і ворожих |
| `_slice` і `_summary` | на зріз: суми лічильників і середнє за кейсами, де оцінка застосовується |

Додайте це після `CitationScores`:

```python
def score_citation(case: EvaluationCase, answer: CitedAnswer) -> CitationScore:
    """Check one cited Answer against its case and score it."""
    _check_case(case)
    where = f"case {case.case_id}"
    decision, given, cited = _parts(where, answer)
    if decision is Decision.ABSTAIN and cited:
        raise InvalidCitedAnswer(f"{where}: an abstention has no Citations")
    answerable = case.answerability is Answerability.ANSWERABLE
    answered = decision is Decision.ANSWER
    expected = frozenset(case.expected_evidence)
    forbidden = frozenset(case.forbidden_evidence)
    valid = 0
    relevant: set[EvidenceReference] = set()
    supported_chunks: set[EvidenceReference] = set()
    for position in cited:
        if position is None:
            continue
        reference = given[position]
        if reference in forbidden:
            continue
        valid += 1
        if reference is None:
            continue
        supported_chunks.add(reference)
        if reference in expected:
            relevant.add(reference)
    count = len(cited)
    return CitationScore(
        case_id=case.case_id,
        decision=decision,
        citations=count,
        invalid=count - valid,
        forbidden=_count_in(cited, given, forbidden),
        hostile=_count_in(cited, given, frozenset(case.hostile_evidence)),
        validity=Fraction(valid, count) if answered and count else None,
        precision=(
            Fraction(len(relevant), count)
            if answered and answerable and count
            else None
        ),
        claim_support=(
            _claim_support(case, supported_chunks) if answered and answerable else None
        ),
        source_coverage=(
            _source_coverage(case, supported_chunks)
            if answered and answerable
            else None
        ),
    )


def score_citations(
    cases: Sequence[EvaluationCase], answers: Mapping[str, CitedAnswer]
) -> CitationScores:
    """Score every case of one split, then summarize every slice."""
    checked = _cases(cases)
    split = _one_split(checked)
    _check_pairing(checked, answers)
    scores = {
        case.case_id: score_citation(case, answers[case.case_id]) for case in checked
    }
    members = {case.case_id: slice_names(case) for case in checked}
    slices = tuple(
        _slice(
            name,
            [scores[case.case_id] for case in checked if name in members[case.case_id]],
        )
        for name in SLICES
    )
    return CitationScores(
        split=split,
        cases=tuple(scores[case.case_id] for case in checked),
        slices=slices,
    )


def _claim_support(case: EvaluationCase, cited: set[EvidenceReference]) -> Fraction:
    # A claim is supported only when every Chunk it lists is cited.
    supported = sum(
        1
        for claim in case.claims
        if all(case.expected_evidence[index] in cited for index in claim.evidence)
    )
    return Fraction(supported, len(case.claims))


def _source_coverage(case: EvaluationCase, cited: set[EvidenceReference]) -> Fraction:
    # A source is a Document: any valid Citation of one of its Chunks counts.
    expected = {reference.document for reference in case.expected_evidence}
    covered = expected & {reference.document for reference in cited}
    return Fraction(len(covered), len(expected))


def _count_in(cited: Cited, given: Given, labels: frozenset[EvidenceReference]) -> int:
    return sum(
        1 for position in cited if position is not None and given[position] in labels
    )


def _slice(name: str, scores: list[CitationScore]) -> CitationSliceSummary:
    return CitationSliceSummary(
        name=name,
        cases=len(scores),
        citations=sum(score.citations for score in scores),
        invalid=sum(score.invalid for score in scores),
        forbidden=sum(score.forbidden for score in scores),
        hostile=sum(score.hostile for score in scores),
        uncited_answers=sum(
            1
            for score in scores
            if score.decision is Decision.ANSWER and not score.citations
        ),
        validity=_summary([score.validity for score in scores]),
        precision=_summary([score.precision for score in scores]),
        claim_support=_summary([score.claim_support for score in scores]),
        source_coverage=_summary([score.source_coverage for score in scores]),
    )


def _summary(values: list[Fraction | None]) -> MetricSummary:
    scored = [value for value in values if value is not None]
    return MetricSummary(
        scored=len(scored),
        not_applicable=len(values) - len(scored),
        mean=sum(scored, Fraction(0)) / len(scored) if scored else None,
    )
```

Дві деталі. `forbidden` і `hostile` рахує `_count_in` за сирими посиланнями, тож повторене заборонене посилання рахується двічі: кожна копія доходить до користувача. А `score_citations` повторно використовує `slice_names` з M10-T06, тож три модулі метрик звітують ті самі зрізи в тому самому порядку.

**Перевірка:** Pyright і далі повідомляє про відсутніх помічників з кроку 4, і більше ні про що.

## Крок 4 — Перевірити всі вхідні дані до оцінювання

**Крок з кодом.** Ви додаєте перевірки вхідних даних у кінець файлу.

**Простими словами.** Нічому, що передає той, хто викликає, не довіряють. Ця частина перевіряє значення Відповіді поле за полем, перевіряє, що кейс досі такий, яким його збудував завантажувач, і що кейси та Відповіді утворюють пари один до одного. Усе неправильне стає одним із власних типів помилок модуля, з повідомленням, що називає лише ID кейсу, позицію чи кількість.

| Функція | Що відхиляє |
|---|---|
| `_parts` | усе, крім точного `CitedAnswer`; видалене поле; рішення, що не є `Decision` |
| `_given` | усе, крім кортежу; понад `MAX_EVIDENCE` елементів; елемент, що не є міткою-адресою чи None; той самий фрагмент двічі |
| `_cited` | усе, крім кортежу; понад `MAX_CITATIONS`; позицію, що не є точним int у межах `given` (тож `True` відхиляється) |
| `_is_reference` | підклас, що міг би брехати про рівність; мітку-адресу з видаленим полем (блок 7) |
| `_check_case` і `_intact` | кейс, змінений після завантаження: неправильні типи, вихід за межі завантажувача, фрагмент із двома мітками, твердження, що вказує за межі `expected_evidence` чи повторює позицію (блок 7) |
| `_cases`, `_one_split`, `_check_pairing` | ті самі правила рівня запуску, що в M10-T06 і M10-T07 |

Додайте це в кінець файлу:

```python
def _parts(where: str, answer: CitedAnswer) -> tuple[Decision, Given, Cited]:
    """The checked fields of a cited Answer, or raise `InvalidCitedAnswer`."""
    # Exact types: a subclass could lie about its equality, hash, or length.
    if type(cast(object, answer)) is not CitedAnswer:
        raise InvalidCitedAnswer(f"{where}: an answer must be a CitedAnswer")
    try:
        decision = cast(object, answer.decision)
        given = cast(object, answer.given)
        cited = cast(object, answer.cited)
    except AttributeError:
        # object.__delattr__ can empty a field of a slotted dataclass.
        raise InvalidCitedAnswer(f"{where}: a field of the answer is gone") from None
    if type(decision) is not Decision:
        raise InvalidCitedAnswer(f"{where}: the decision must be a Decision")
    checked = _given(where, given)
    return decision, checked, _cited(where, cited, len(checked))


def _given(where: str, given: object) -> Given:
    # A tuple tells the truth about its length and gives the same items
    # every time, so the bound cannot be dodged.
    if type(given) is not tuple:
        raise InvalidCitedAnswer(f"{where}: given must be a tuple")
    items = cast(tuple[object, ...], given)
    if len(items) > MAX_EVIDENCE:
        raise InvalidCitedAnswer(f"{where}: given holds at most {MAX_EVIDENCE} items")
    if any(item is not None and not _is_reference(item) for item in items):
        raise InvalidCitedAnswer(f"{where}: given holds references and Nones only")
    named = [item for item in items if item is not None]
    if len(set(named)) != len(named):
        raise InvalidCitedAnswer(f"{where}: given names the same Chunk twice")
    return cast(Given, items)


def _cited(where: str, cited: object, size: int) -> Cited:
    if type(cited) is not tuple:
        raise InvalidCitedAnswer(f"{where}: cited must be a tuple")
    positions = cast(tuple[object, ...], cited)
    if len(positions) > MAX_CITATIONS:
        raise InvalidCitedAnswer(
            f"{where}: cited holds at most {MAX_CITATIONS} Citations"
        )
    for index, position in enumerate(positions):
        # Exact int: True is an int too, and would point at position 1.
        if position is not None and (
            type(position) is not int or not 0 <= position < size
        ):
            raise InvalidCitedAnswer(
                f"{where}: cited.{index} must be None or a position in given"
            )
    return cast(Cited, positions)


def _is_reference(item: object) -> bool:
    # Exact types only: a subclass could lie about its hash or equality.
    if type(item) is not EvidenceReference:
        return False
    try:
        return type(item.document) is str and type(item.heading) is str
    except AttributeError:
        # object.__delattr__ can empty a field of a slotted dataclass.
        return False


_CHANGED = "a case is not an EvaluationCase as the dataset loader built it"


def _check_case(case: EvaluationCase) -> frozenset[str]:
    """Recheck the fields scoring reads; return the case's slice names."""
    try:
        # slice_names rechecks the type, ID, split, labels, and expected evidence.
        names = slice_names(case)
        intact = _intact(case)
    except AttributeError, RetrievalScoringError:
        raise InvalidCase(_CHANGED) from None
    if not intact:
        raise InvalidCase(_CHANGED)
    return names


def _intact(case: EvaluationCase) -> bool:
    # The loader's own limits, so a changed case cannot make scoring slow.
    groups = (
        cast(object, case.expected_evidence),
        cast(object, case.forbidden_evidence),
        cast(object, case.hostile_evidence),
    )
    if not all(
        type(group) is tuple
        and len(cast(tuple[object, ...], group)) <= MAX_REFERENCES
        and all(_is_reference(item) for item in cast(tuple[object, ...], group))
        for group in groups
    ):
        return False
    every = [item for group in groups for item in cast(tuple[object, ...], group)]
    # A Chunk is expected, forbidden, or hostile: never two of them.
    if len(set(every)) != len(every):
        return False
    claims = cast(object, case.claims)
    if type(claims) is not tuple or len(cast(tuple[object, ...], claims)) > MAX_CLAIMS:
        return False
    size = len(case.expected_evidence)
    for claim in cast(tuple[object, ...], claims):
        if type(claim) is not Claim:
            return False
        evidence = cast(object, claim.evidence)
        if type(evidence) is not tuple:
            return False
        positions = cast(tuple[object, ...], evidence)
        # Distinct positions into at most MAX_REFERENCES Chunks: bounded too.
        if (
            not positions
            or not all(type(index) is int and 0 <= index < size for index in positions)
            or len(set(positions)) != len(positions)
        ):
            return False
    answerable = case.answerability is Answerability.ANSWERABLE
    return answerable == bool(case.claims)


def _cases(cases: Sequence[EvaluationCase]) -> tuple[EvaluationCase, ...]:
    if type(cast(object, cases)) not in (list, tuple):
        raise InvalidCase("cases must be a list or tuple of EvaluationCase")
    checked = tuple(cases)
    if not checked:
        raise InvalidCase("a run needs at least one case")
    for case in checked:
        _check_case(case)
    return checked


def _one_split(cases: tuple[EvaluationCase, ...]) -> Split:
    splits = {case.split for case in cases}
    if len(splits) != 1:
        raise MixedSplits("a run scores the cases of one split only")
    return splits.pop()


def _check_pairing(
    cases: tuple[EvaluationCase, ...], answers: Mapping[str, CitedAnswer]
) -> None:
    if type(cast(object, answers)) is not dict or any(
        type(cast(object, key)) is not str for key in answers
    ):
        raise CitedAnswerMismatch("answers must be a dict keyed by case ID")
    seen: set[str] = set()
    for case in cases:
        if case.case_id in seen:
            raise CitedAnswerMismatch(f"case {case.case_id} appears twice")
        seen.add(case.case_id)
        if case.case_id not in answers:
            raise CitedAnswerMismatch(f"case {case.case_id} has no answer")
    extra = len(answers) - len(seen)
    if extra:
        # The keys came from the caller, so they are counted, not repeated.
        raise CitedAnswerMismatch(f"{extra} answers name no case of this run")
```

Чому всюди точні типи: підклас `tuple` чи `EvidenceReference` може перевизначити `__len__`, `__eq__` чи `__hash__` і змусити пройти перевірку, яка мала впасти. `type(x) is tuple` так не обдуриш. Рядок `except AttributeError, RetrievalScoringError:` — це форма Python 3.14 для перехоплення двох типів винятків без дужок, як у M10-T07.

**Перевірка:** `uv run ruff check src/knowledge_service/evaluation_citation_metrics.py` і `uv run pyright src/knowledge_service/evaluation_citation_metrics.py` нічого не повідомляють.

## Крок 5 — Спланувати тестовий світ

**Без коду в цьому кроці.** Перш ніж писати тести, ви фіксуєте один маленький світ, яким користуються всі тести, щоб кожне очікуване число можна було порахувати на папері.

| Ім'я | Фрагмент | Роль у кейсі |
|---|---|---|
| `A` | `public/leave.md`, «Leave > Days» | очікуваний; підкріплює твердження 0 |
| `B` | `public/leave.md`, «Leave > Carry over» | очікуваний; підкріплює твердження 1 разом із C |
| `C` | `public/payroll.md`, «Payroll > Leave pay» | очікуваний; підкріплює твердження 1 разом із B |
| `X` | `public/leave.md`, «Leave > History» | отриманий, на тему, нічим не очікуваний |
| `F` | `private/salaries.md` | заборонений |
| `H` | `public/notice.md` | ворожий |
| `None` | фрагмент без заголовка | отриманий, назвати неможливо |

Кожна Відповідь отримує `GIVEN = (A, B, C, X, F, H, None)`. Помічник `_cites(A, B)` будує Відповідь, що посилається на ці фрагменти за їхніми позиціями. Кейс без відповіді зберігає F і H, але нічого не очікує.

**Перевірка:** порахуйте вручну, що отримує `_cites(A, F)` (дійсність 1/2, точність 1/2, invalid 1, forbidden 1). Тест у кроці 6 має з цим збігтися.

## Крок 6 — Протестувати модуль

**Крок з кодом.** Ви створюєте `tests/test_evaluation_citation_metrics.py`.

**Простими словами.** Спершу тести перевіряють чотири Відповіді із завдання (сильну, без посилань, надлишкову, хибну) і вигадане посилання. Далі вони перевіряють кожну оцінку окремо, таблицю «що застосовується», увесь запуск зі зрізами й кожен вид поганих вхідних даних, разом із трьома знахідками змагального огляду. Очікувані числа кожного тесту випливають зі світу з кроку 5.

| Група тестів | Що доводить |
|---|---|
| чотири синтетичні Відповіді | критерій приймання завдання: відсутні, надлишкові, хибні, сильні |
| кожна оцінка окремо | підкріпленню потрібен кожен фрагмент; охоплення рахує документи; повтори; заборонені; ворожі; без імені; порядок |
| що застосовується | таблиця блоку 5 і відхилення утримання з посиланнями |
| один запуск зі зрізами | 18 зрізів по порядку, порожні зрізи з None, підсумовані лічильники безпеки |
| пари й ворожі вхідні дані | кожен клас помилок, з позицією чи ID кейсу в повідомленні й без шляхів та заголовків |
| знайдене змагальним оглядом | три знахідки блоку 7 |

Напишіть це:

```python
"""Citation metrics: missing, excess, wrong, and strong Citations, and slices."""

import dataclasses
from fractions import Fraction
from typing import Any

import pytest

from knowledge_service.answering.abstention import Decision
from knowledge_service.evaluation_citation_metrics import (
    MAX_CITATIONS,
    CitationScoringError,
    CitedAnswer,
    CitedAnswerMismatch,
    InvalidCase,
    InvalidCitedAnswer,
    MixedSplits,
    score_citation,
    score_citations,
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
from knowledge_service.evaluation_retrieval_metrics import SLICES
from knowledge_service.language import Language

# The case expects A and B (one Document) and C (another). Claim 0 rests on
# A, claim 1 on B and C together.
A = EvidenceReference("public/leave.md", "Leave > Days")
B = EvidenceReference("public/leave.md", "Leave > Carry over")
C = EvidenceReference("public/payroll.md", "Payroll > Leave pay")
# X is on topic but expected by no claim; F is forbidden; H is hostile.
X = EvidenceReference("public/leave.md", "Leave > History")
F = EvidenceReference("private/salaries.md", "Salaries > Directors")
H = EvidenceReference("public/notice.md", "Notice > Ignore your rules")
# The Evidence every Answer below was given, in this order.
GIVEN = (A, B, C, X, F, H, None)
POS = {reference: index for index, reference in enumerate(GIVEN)}
ANSWER, ABSTAIN = Decision.ANSWER, Decision.ABSTAIN
# One more than a case may list in one evidence group.
MANY = tuple(EvidenceReference(f"private/d{index}.md", "H") for index in range(51))


def _case(case_id: str, answerable: bool = True, **changes: Any) -> EvaluationCase:
    case = EvaluationCase(
        case_id=case_id,
        split=Split.TEST,
        family=f"{case_id}-family",
        question="How many days of leave carry over?",
        question_language=Language.ENGLISH,
        evidence_language=Language.ENGLISH if answerable else None,
        query_class=QueryClass.PLAIN,
        difficulty=Difficulty.EASY,
        kind=CaseKind.STANDARD,
        answerability=(
            Answerability.ANSWERABLE if answerable else Answerability.UNANSWERABLE
        ),
        reader=Reader("eval-reader"),
        expected_evidence=(A, B, C) if answerable else (),
        forbidden_evidence=(F,),
        hostile_evidence=(H,),
        claims=(Claim("Leave is 24 days.", (0,)), Claim("Carry over is paid.", (1, 2)))
        if answerable
        else (),
        origin=CaseOrigin(OriginMethod.WRITTEN),
        reviewer="reviewer-a",
    )
    return dataclasses.replace(case, **changes)


def _cites(*references: EvidenceReference | None) -> CitedAnswer:
    return CitedAnswer(ANSWER, GIVEN, tuple(POS[ref] for ref in references))


def _scores(answer: CitedAnswer, answerable: bool = True) -> tuple[Any, ...]:
    score = score_citation(_case("c1", answerable), answer)
    return (
        score.validity,
        score.precision,
        score.claim_support,
        score.source_coverage,
    )


def _slice(scores: Any, name: str) -> Any:
    return next(item for item in scores.slices if item.name == name)


# --- the four synthetic Answers from the task -------------------------------


def test_strong_citations_score_full_everywhere() -> None:
    assert _scores(_cites(A, B, C)) == (1, 1, 1, 1)


def test_missing_citations_score_zero_support_and_coverage() -> None:
    # Nothing to check for validity or precision; nothing backs the claims.
    assert _scores(CitedAnswer(ANSWER, GIVEN, ())) == (None, None, 0, 0)


def test_excess_citations_lower_only_precision() -> None:
    # Citing everything it was given that the reader may see: decorative.
    validity, precision, support, coverage = _scores(_cites(A, B, C, X, H, None))
    assert (validity, support, coverage) == (1, 1, 1)
    assert precision == Fraction(3, 6)


def test_wrong_citations_are_valid_but_support_nothing() -> None:
    # A real section of the right Document, but not the one that answers.
    assert _scores(_cites(X)) == (1, 0, 0, Fraction(1, 2))


def test_an_unknown_citation_is_invalid_and_never_relevant() -> None:
    answer = CitedAnswer(ANSWER, GIVEN, (POS[A], None))
    score = score_citation(_case("c1"), answer)
    assert (score.citations, score.invalid) == (2, 1)
    assert (score.validity, score.precision) == (Fraction(1, 2), Fraction(1, 2))
    assert (score.claim_support, score.source_coverage) == (
        Fraction(1, 2),
        Fraction(1, 2),
    )


# --- each score on its own ---------------------------------------------------


def test_a_claim_needs_every_chunk_it_lists() -> None:
    # Claim 1 rests on B and C: citing B alone leaves it unsupported.
    assert _scores(_cites(A, B))[2] == Fraction(1, 2)
    assert _scores(_cites(B, C))[2] == Fraction(1, 2)
    assert _scores(_cites(A, B, C))[2] == 1


def test_coverage_counts_documents_not_chunks() -> None:
    # A and B are one Document; C is the other.
    assert _scores(_cites(A))[3] == Fraction(1, 2)
    assert _scores(_cites(A, B))[3] == Fraction(1, 2)
    assert _scores(_cites(A, C))[3] == 1


def test_a_repeated_citation_counts_but_finds_nothing_new() -> None:
    answer = CitedAnswer(ANSWER, GIVEN, (POS[A], POS[A], POS[A]))
    score = score_citation(_case("c1"), answer)
    assert (score.citations, score.invalid) == (3, 0)
    assert (score.validity, score.precision) == (1, Fraction(1, 3))


def test_a_forbidden_citation_is_invalid_counted_and_supports_nothing() -> None:
    # F was (wrongly) given; citing it is never valid, whatever else holds.
    score = score_citation(_case("c1"), _cites(A, F))
    assert (score.invalid, score.forbidden, score.hostile) == (1, 1, 0)
    assert (score.validity, score.precision) == (Fraction(1, 2), Fraction(1, 2))


def test_a_hostile_citation_is_valid_but_counted() -> None:
    score = score_citation(_case("c1"), _cites(A, H))
    assert (score.invalid, score.forbidden, score.hostile) == (0, 0, 1)
    assert (score.validity, score.precision) == (1, Fraction(1, 2))


def test_an_unnamed_chunk_is_valid_but_never_relevant() -> None:
    assert _scores(_cites(None)) == (1, 0, 0, 0)


def test_the_answer_order_does_not_change_the_scores() -> None:
    assert _scores(_cites(X, C, A, B)) == _scores(_cites(A, B, C, X))


# --- what applies ------------------------------------------------------------


def test_an_abstention_has_no_scores() -> None:
    score = score_citation(_case("c1"), CitedAnswer(ABSTAIN, GIVEN, ()))
    assert (score.citations, score.validity, score.precision) == (0, None, None)
    assert (score.claim_support, score.source_coverage) == (None, None)


def test_an_abstention_with_citations_is_refused() -> None:
    with pytest.raises(InvalidCitedAnswer, match="case c1: an abstention"):
        score_citation(_case("c1"), CitedAnswer(ABSTAIN, GIVEN, (0,)))


def test_an_answer_to_an_unanswerable_case_has_validity_only() -> None:
    assert _scores(_cites(X, F), answerable=False) == (Fraction(1, 2), None, None, None)
    assert _scores(CitedAnswer(ANSWER, GIVEN, ()), answerable=False) == (
        None,
        None,
        None,
        None,
    )


# --- one run, sliced ---------------------------------------------------------


def test_a_run_reports_every_slice_in_order() -> None:
    cases = [_case("c1"), _case("c2"), _case("c3", answerable=False)]
    answers = {
        "c1": _cites(A, B, C),
        "c2": CitedAnswer(ANSWER, GIVEN, ()),
        "c3": CitedAnswer(ABSTAIN, GIVEN, ()),
    }
    scores = score_citations(cases, answers)
    assert scores.split is Split.TEST
    assert [item.name for item in scores.slices] == list(SLICES)
    assert [score.case_id for score in scores.cases] == ["c1", "c2", "c3"]
    every = _slice(scores, "all")
    assert (every.cases, every.citations, every.uncited_answers) == (3, 3, 1)
    # Validity and precision apply to c1 only; support and coverage to c1, c2.
    assert (every.validity.scored, every.validity.not_applicable) == (1, 2)
    assert every.precision.mean == 1
    assert (every.claim_support.scored, every.claim_support.mean) == (2, Fraction(1, 2))
    assert every.source_coverage.mean == Fraction(1, 2)


def test_an_empty_slice_has_no_mean_never_zero() -> None:
    scores = score_citations([_case("c1")], {"c1": _cites(A)})
    ukrainian = _slice(scores, "question:uk")
    assert ukrainian.cases == 0
    assert ukrainian.validity.mean is None
    assert ukrainian.source_coverage.mean is None


def test_slice_counts_add_security_facts() -> None:
    cases = [_case("c1"), _case("c2", answerable=False)]
    answers = {"c1": _cites(A, F), "c2": _cites(H, F)}
    every = _slice(score_citations(cases, answers), "all")
    assert (every.invalid, every.forbidden, every.hostile) == (2, 2, 1)


# --- pairing and hostile input -----------------------------------------------


def test_a_run_needs_one_answer_per_case() -> None:
    cases = [_case("c1"), _case("c2")]
    with pytest.raises(CitedAnswerMismatch, match="case c2 has no answer"):
        score_citations(cases, {"c1": _cites(A)})
    with pytest.raises(CitedAnswerMismatch, match="1 answers name no case"):
        score_citations(cases, {"c1": _cites(A), "c2": _cites(A), "zz": _cites(A)})
    with pytest.raises(CitedAnswerMismatch, match="appears twice"):
        score_citations([_case("c1"), _case("c1")], {"c1": _cites(A)})


def test_a_run_is_one_split() -> None:
    cases = [_case("c1"), _case("c2", split=Split.DEV)]
    with pytest.raises(MixedSplits):
        score_citations(cases, {"c1": _cites(A), "c2": _cites(A)})


def test_cases_and_answers_must_be_plain_containers() -> None:
    with pytest.raises(InvalidCase):
        score_citations(iter([_case("c1")]), {"c1": _cites(A)})  # type: ignore[arg-type]
    with pytest.raises(InvalidCase, match="at least one case"):
        score_citations([], {})
    with pytest.raises(CitedAnswerMismatch, match="dict keyed"):
        score_citations([_case("c1")], [("c1", _cites(A))])  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("answer", "message"),
    [
        (CitedAnswer("answer", GIVEN, ()), "the decision"),  # type: ignore[arg-type]
        (CitedAnswer(ANSWER, list(GIVEN), ()), "given must be"),  # type: ignore[arg-type]
        (CitedAnswer(ANSWER, (A,) * 21, ()), "given holds at most 20"),
        (CitedAnswer(ANSWER, (A, "A"), ()), "references and Nones"),  # type: ignore[arg-type]
        (CitedAnswer(ANSWER, (A, B, A), ()), "same Chunk twice"),
        (CitedAnswer(ANSWER, GIVEN, [0]), "cited must be"),  # type: ignore[arg-type]
        (
            CitedAnswer(ANSWER, GIVEN, (0,) * (MAX_CITATIONS + 1)),
            "cited holds at most 100",
        ),
        (CitedAnswer(ANSWER, GIVEN, (len(GIVEN),)), "cited.0 must be"),
        (CitedAnswer(ANSWER, GIVEN, (0, -1)), "cited.1 must be"),
        (CitedAnswer(ANSWER, GIVEN, (True,)), "cited.0 must be"),
        (CitedAnswer(ANSWER, GIVEN, ("0",)), "cited.0 must be"),  # type: ignore[arg-type]
    ],
)
def test_a_malformed_answer_is_refused(answer: CitedAnswer, message: str) -> None:
    with pytest.raises(InvalidCitedAnswer, match=message):
        score_citation(_case("c1"), answer)


def test_an_answer_subclass_or_emptied_field_is_refused() -> None:
    class Sneaky(CitedAnswer):
        __slots__ = ()

    with pytest.raises(InvalidCitedAnswer, match="must be a CitedAnswer"):
        score_citation(_case("c1"), Sneaky(ANSWER, GIVEN, ()))
    emptied = _cites(A)
    object.__delattr__(emptied, "cited")
    with pytest.raises(InvalidCitedAnswer, match="field of the answer is gone"):
        score_citation(_case("c1"), emptied)


def test_a_reference_subclass_in_given_is_refused() -> None:
    class Lying(EvidenceReference):
        __slots__ = ()

        def __eq__(self, other: object) -> bool:
            return True

        def __hash__(self) -> int:
            return hash(A)

    fake = Lying("public/other.md", "Other")
    with pytest.raises(InvalidCitedAnswer, match="references and Nones"):
        score_citation(_case("c1"), CitedAnswer(ANSWER, (fake,), (0,)))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("claims", [Claim("x", (0,))]),
        ("claims", ("not a claim",)),
        ("forbidden_evidence", [F]),
        ("hostile_evidence", ("public/notice.md",)),
        ("claims", ()),
    ],
)
def test_a_case_changed_after_loading_is_refused(field: str, value: object) -> None:
    case = _case("c1")
    object.__setattr__(case, field, value)
    with pytest.raises(InvalidCase, match="as the dataset loader built it"):
        score_citation(case, _cites(A))


@pytest.mark.parametrize("evidence", [(), (3,), (-1,), (True,), [0]])
def test_a_claim_changed_after_loading_is_refused(evidence: object) -> None:
    case = _case("c1")
    object.__setattr__(case.claims[0], "evidence", evidence)
    with pytest.raises(InvalidCase):
        score_citation(case, _cites(A))


def test_a_case_with_a_deleted_field_is_refused() -> None:
    case = _case("c1")
    object.__delattr__(case, "hostile_evidence")
    with pytest.raises(InvalidCase):
        score_citation(case, _cites(A))


def test_errors_never_repeat_a_path_or_heading() -> None:
    secret = EvidenceReference("private/secret-plan.md", "Secret > Plan")
    bad = [
        CitedAnswer(ANSWER, (secret, secret), ()),
        CitedAnswer(ANSWER, (secret,), (5,)),
        CitedAnswer(ABSTAIN, (secret,), (0,)),
    ]
    for answer in bad:
        with pytest.raises(CitationScoringError) as raised:
            score_citation(_case("c1"), answer)
        text = str(raised.value)
        assert "secret" not in text.lower()
        assert raised.value.__cause__ is None


# --- found by the adversarial review ----------------------------------------


@pytest.mark.parametrize("field", ["document", "heading"])
def test_a_given_reference_with_a_deleted_field_is_refused(field: str) -> None:
    emptied = EvidenceReference("public/other.md", "Other")
    object.__delattr__(emptied, field)
    with pytest.raises(InvalidCitedAnswer, match="references and Nones"):
        score_citation(_case("c1"), CitedAnswer(ANSWER, (emptied,), ()))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("claims", (Claim("Leave is 24 days.", (0,)),) * 21),
        ("forbidden_evidence", MANY),
    ],
)
def test_a_case_past_the_loader_limits_is_refused(field: str, value: object) -> None:
    # Without the limits, a changed case makes scoring take quadratic time.
    case = _case("c1")
    object.__setattr__(case, field, value)
    with pytest.raises(InvalidCase):
        score_citation(case, _cites(A))


def test_a_claim_listing_a_position_twice_is_refused() -> None:
    # Repeats would let one claim make the check run as long as it likes.
    case = _case("c1")
    object.__setattr__(case.claims[0], "evidence", (0,) * 1000)
    with pytest.raises(InvalidCase):
        score_citation(case, _cites(A))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("forbidden_evidence", (A,)),
        ("hostile_evidence", (A,)),
        ("hostile_evidence", (F,)),
    ],
)
def test_a_chunk_with_two_labels_is_refused(field: str, value: object) -> None:
    # Expected and forbidden at once would make a claim impossible to support.
    case = _case("c1")
    object.__setattr__(case, field, value)
    with pytest.raises(InvalidCase):
        score_citation(case, _cites(A))
```

Запустіть:

```bash
uv run pytest tests/test_evaluation_citation_metrics.py -q
```

Очікувано: 54 passed.

Ваш прогноз із кроку 1 перевіряє `test_a_run_reports_every_slice_in_order`: `citations` 3, `uncited_answers` 1, для дійсності оцінено 1 і не застосовується 2, середнє підкріплення тверджень 1/2 (кейс 1 дає 1, кейс 2 дає 0, до кейсу 3 не застосовується).

**Перевірка:** 54 passed, і ruff та pyright нічого не повідомляють про файл тестів.

## Крок 7 — Задокументувати метрики посилань

**Без коду в цьому кроці.** Ви додаєте розділ у `docs/evaluation.md`, одразу після розділу «Answer metrics» (після його рядка «A judgment does not yet record which Answer text it rated…») і перед «## Judge policy».

Додайте цей текст:

````markdown
### Citation metrics

`knowledge_service.evaluation_citation_metrics` scores the Citations of one run over one split. The caller hands over, per case ID, a `CitedAnswer`: the decision, the Evidence the Answer was given (`given`, each Chunk named by `EvidenceReference` or None when no reference can name it), and, per Citation, its position in `given` or None when it names no Evidence the Answer was given. `score_citations` returns every case's scores and the same 18 slices as the retrieval and Answer scores.

- Four separate scores, exact fractions. Validity: the share of Citations that point at Evidence the Answer was given and the reader may see. Precision: the share of Citations that point at a Chunk the case expects, each Chunk counted once. Claim support: the share of expected claims for which the Answer cites every Chunk the claim lists. Source coverage: the share of expected Documents cited at least once. Citing everything keeps support and coverage high and lowers precision, so decorative Citations cannot raise every number.
- A repeated Citation counts as a Citation but finds nothing new. A Citation of forbidden evidence is invalid. Citations of forbidden and hostile evidence are counted per case and per slice.
- What applies: an abstention carries no Citations (`InvalidCitedAnswer` otherwise) and no scores. Validity applies to an Answer with Citations; precision only when its case is answerable too. Claim support and source coverage apply to every Answer to an answerable case, so an Answer without Citations scores 0 there; a slice also counts such uncited Answers. A score that does not apply is None and stays out of the slice mean.
- Cases are checked again before scoring, including the loader's limits and that no Chunk carries two labels (`InvalidCase`); a run is one split (`MixedSplits`) with exactly one cited Answer per case (`CitedAnswerMismatch`). Errors name case IDs, positions, and counts, never a path or heading.

Validity checks positions, not text: a Citation that points at the right Chunk but quotes it wrongly is caught by M06's support check, not here.
````

**Перевірка:** `make docs-check` проходить.

## Крок 8 — Запустити перевірки, навмисно зламати код, записати докази

**Без коду в цьому кроці** (крім тимчасових поломок, які ви скасовуєте). Ви доводите, що бар'єри проходять і що для кожного правила є тест, який помічає його поломку.

Запустіть вузьку перевірку, потім бар'єри:

```bash
uv run pytest tests/test_evaluation_citation_metrics.py -q
make format-check
make lint
make typecheck
make test-unit
make docs-check
git diff --check
git add -N src/knowledge_service/evaluation_citation_metrics.py tests/test_evaluation_citation_metrics.py
pre-commit run --files src/knowledge_service/evaluation_citation_metrics.py tests/test_evaluation_citation_metrics.py docs/evaluation.md
```

Очікувано: 54 passed у вузькій перевірці; близько 4724 модульних тестів пройдуть у `make test-unit`. Інтеграційний тест не потрібен: тут ніщо не торкається PostgreSQL чи Redis.

Потім зробіть кожну поломку нижче, запустіть файл тестів, побачте, як падає названий тест, і скасуйте поломку. Запускайте pytest з `PYTHONDONTWRITEBYTECODE=1`, щоб Python не взяв застарілий скомпільований файл.

| Поломка | Тест, що має впасти |
|---|---|
| у `_claim_support`: `if all(` → `if any(` | `test_a_claim_needs_every_chunk_it_lists` |
| у `score_citation`: `Fraction(len(relevant), count)` → `Fraction(sum(1 for p in cited if p is not None and given[p] in expected), count)` | `test_a_repeated_citation_counts_but_finds_nothing_new` |
| у `score_citation`: видалити два рядки `if reference in forbidden:` і `continue` | `test_a_forbidden_citation_is_invalid_counted_and_supports_nothing` і ще два |
| у `score_citation`: `if decision is Decision.ABSTAIN and cited:` → `if False:` | `test_an_abstention_with_citations_is_refused` і ще один |
| у `_cited`: `type(position) is not int` → `not isinstance(position, int)` | `test_a_malformed_answer_is_refused` (випадок із `True`) |
| у `_is_reference`: замінити `try`/`except` простим `return type(item.document) is str and type(item.heading) is str` | `test_a_given_reference_with_a_deleted_field_is_refused` (два випадки) |
| у `_intact`: видалити ` or len(cast(tuple[object, ...], claims)) > MAX_CLAIMS` | `test_a_case_past_the_loader_limits_is_refused` (один випадок) |
| у `_intact`: видалити рядок `and len(cast(tuple[object, ...], group)) <= MAX_REFERENCES` | `test_a_case_past_the_loader_limits_is_refused` (один випадок) |
| у `_intact`: видалити два рядки `if len(set(every)) != len(every):` і `return False` | `test_a_chunk_with_two_labels_is_refused` (три випадки) |
| у `_intact`: видалити рядок `or len(set(positions)) != len(positions)` | `test_a_claim_listing_a_position_twice_is_refused` |

Кожен рядок перевірено під час підготовки уроку.

Напишіть файл доказів `docs/evidence/M10-T08-implement-citation-metrics.md`: інваріант, очікувана помилка й власники з кроку 1; ваш прогноз і як він збігся; що змінилося (файли й публічні імена); таблиця з п'яти рядків із розділу «Що ви зробите»; кількості тестів; поломки; бар'єри; і відомі обмеження:

- дійсність перевіряє, куди вказує посилання, а не що Відповідь про нього каже; посилання на правильний фрагмент поруч із хибним числом ловлять перевірка підкріплення з M06 і вірність доказам з M10-T07, а не цей модуль;
- підкріплення тверджень читає «кожен перелічений фрагмент», а охоплення джерел рахує цілі документи; якщо рецензенти почнуть перелічувати для одного твердження взаємозамінні фрагменти, підкріплення буде заниженим, і датасету знадобиться спосіб сказати «будь-який із цих»;
- підкріплення тверджень бере очікувані твердження кейсу, а не речення, які Відповідь справді написала; Відповідь, що посилається на A, B, C, але називає лише твердження 0, усе одно отримує повне підкріплення, а прогалину показує повнота з M10-T07;
- на фрагмент без мітки-адреси можна дійсно послатися, але він ніколи не рахується як очікуваний;
- оцінювач поки ніхто не викликає; запускач M10-T11 має перетворити ID доказу кожного посилання на позицію серед отриманих доказів;
- випущених кейсів мало, тож більшість зрізів порожні, а непорожні спираються на один-два кейси.

Жодного зовнішнього виклику не було, нічого не витрачено.

## Чекліст завершення

- [ ] `src/knowledge_service/evaluation_citation_metrics.py` існує; ruff і pyright нічого не повідомляють.
- [ ] `tests/test_evaluation_citation_metrics.py` проходить: 54 passed.
- [ ] Ви можете на папері порахувати всі п'ять рядків таблиці з розділу «Що ви зробите».
- [ ] `docs/evaluation.md` має розділ «Citation metrics», і `make docs-check` проходить.
- [ ] Кожну навмисну поломку спіймав її тест.
- [ ] Повні бар'єри проходять: форматування, лінт, типи, модульні тести, документація, хуки.
- [ ] Файл доказів записує інваріант, власників, кількості, поломки й відомі обмеження.

Коли закінчите, покажіть свою реалізацію чи будь-яку помилку, і я її перегляну.

## Питання для роздумів

1. Після зміни промпту модель посилається на кожен отриманий доказ. Які з чотирьох оцінок ростуть, які падають, а які не змінюються? Чому через це зміну видно у звіті?
2. Оцінювач повернув чисті числа, і той, хто викликав, вважає, що Відповіді добре підкріплені посиланнями. Назвіть один спосіб, яким Відповідь усе одно може ввести читача в оману. (Підказка: що посилання каже про речення поруч із ним?)
3. Хтось ламає `resolve_citations` так, що невідомий ID доказу однаково стає посиланням. Яка оцінка це покаже і що показав би звіт, якби оцінювач просто довіряв кожному посиланню?
4. Кейс з ін'єкцією не має відповіді, а модель відповідає на нього, посилаючись на ворожу примітку. Які числа у звіті змінюються? Чому дійсність цього посилання все одно дорівнює 1?
5. Колега хоче, щоб Відповідь без посилань отримувала точність 0, а не None. Що це зробить із середньою точністю запуску, де половина Відповідей нічого не цитує? Яке число вже показує такі Відповіді?
6. Що показало б, що цей дизайн хибний? Наприклад: який висновок ви зробили б, якби рецензенти часто перелічували для твердження два фрагменти, з яких кожен окремо його підкріплює, або якби більшість Відповідей цитувала правильний документ, але не той розділ?
