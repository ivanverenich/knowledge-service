# M10-T06 — Реалізувати метрики пошуку

English version: [M10-T06-implement-retrieval-metrics.md](M10-T06-implement-retrieval-metrics.md)

Завдання: [M10-T06 — Implement retrieval metrics](../curriculum/milestones/M10-evaluation-and-observability/M10-T06-implement-retrieval-metrics.md)

## Що ви зробите

У M10-T05 ви випустили перші перевірені кейси оцінювання (Evaluation Cases). Кожен кейс називає фрагменти (Chunks), які відповідають на його Питання. Поки що ніщо не перетворює результат пошуку на оцінку за цими кейсами. У цьому уроці ви пишете оцінювач: даєте йому список фрагментів, які пошук повернув для кожного кейсу, і він каже, наскільки добре пошук упорався, для кожного кейсу й для кожної групи кейсів.

Конкретний приклад. Кейс очікує два фрагменти, A і B. Пошук повертає чотири фрагменти в такому порядку: X, A, Y, B. Оцінювач каже:

| Оцінка | Значення | Чому |
|---|---|---|
| Recall@1 | 0 | у топ-1 нічого релевантного |
| Recall@3 | 1/2 | A у топ-3, B ні |
| Recall@5 | 1 | обидва в топ-5 |
| Reciprocal rank | 1/2 | перший релевантний фрагмент на місці 2 |
| nDCG@3 | 0.3869 | A на місці 2 дає 0.631, найкраще можливе — 1 + 0.631 |
| nDCG@5 | 0.6509 | A і B дають 0.631 + 0.431, найкраще можливе — 1 + 0.631 |

Потім він усереднює такі оцінки за групами кейсів, які називають зрізами (slices): усі українські Питання, усі кейси, де питають українською, а відповідь в англійському тексті, усі питання про таблиці тощо. Наступні уроки порівнюють ці числа між запусками, щоб помітити, коли пошук погіршився.

Цей урок містить код. Кроки 2–7 пишуть код і тести: nDCG в наявному модулі метрик, один новий модуль і два файли тестів. Крок 1 — читання й прогноз. Крок 8 додає розділ документації, а крок 9 запускає перевірки, навмисно ламає код і записує докази. Тут ніщо не звертається до бази даних, мережі чи платної моделі.

| Що просить завдання | Де це зроблено |
|---|---|
| Сформулювати інваріант, очікувану відмову і хто відповідає за повтори та авторизацію | Крок 1; блок 7 нижче |
| Recall@k, MRR і nDCG | Блоки 2 і 3; кроки 2 і 5 |
| Стабільні мітки релевантності | Блоки 1 і 3; крок 5 |
| Поведінка на порожньому вході | Блок 4; кроки 4 і 5 |
| Агрегація за зрізами | Блок 5; крок 5 |
| Тести успіху, меж і типізованих відмов | Кроки 3 і 7; блок 6 |
| Відомі іграшкові ранжування дають пораховані вручну оцінки | Блок 2; кроки 3 і 7 |
| Що спростувало б дизайн | Питання для роздумів 6 |

Терміни, які знадобляться:

- **Ранжування** (ranking): упорядкований список фрагментів, який один пошук повернув на одне Питання. Місце 1 — верхній результат.
- **Релевантний фрагмент**: фрагмент, який називає `expected_evidence` кейсу, тож добрий пошук має його повернути.
- **Поріг k** (cut-off): скільки верхніх місць дивиться оцінка. Recall@5 дивиться топ-5.
- **Recall@k**: частка релевантних фрагментів, знайдених у топ-k. Два релевантні, один знайдено: 1/2.
- **Reciprocal rank і MRR**: 1, поділене на місце першого релевантного фрагмента (місце 4 дає 1/4, нічого не знайдено — 0). MRR, середній reciprocal rank, — це його середнє за багатьма кейсами.
- **nDCG@k** (normalized discounted cumulative gain): оцінка, яка винагороджує релевантні фрагменти тим більше, чим вище вони стоять, і масштабована так, що найкращий можливий порядок дає 1. Блок 2 розбирає її покроково.
- **Зріз** (slice): названа група кейсів, наприклад `question:uk` (усі кейси, де питають українською). Оцінка зрізу — середнє за його кейсами.
- **Кейс без відповіді** (unanswerable case): кейс, де правильний результат — «у корпусі цього немає». Він не очікує жодного фрагмента.

## Перш ніж почати

Цей розділ пояснює кожне рішення, від якого залежить код. Кожен блок показує конкретну ситуацію, що йде не так без цього рішення і що натомість робить код.

### 1. Мітка називає фрагмент шляхом і заголовком, а не ID

Для кожного поверненого фрагмента оцінювач має вирішити, чи очікує його кейс. Цей блок пояснює, чому він порівнює імена, які може прочитати людина, а не ID з бази даних.

**Ситуація.** Ваш випущений кейс очікує один фрагмент документа `kubernetes/en/concepts/workloads/pods/init-containers.md` під заголовком `Init containers > Understanding init containers`. Набір даних випущено у вівторок. У середу ви знову імпортуєте корпус у свіжу базу для оцінювання.

| Момент | База даних | Випущений кейс | Що сказала б мітка за ID фрагмента |
|---|---|---|---|
| Вівторок | фрагмент має ID `0193…a1` | очікує цей фрагмент | релевантний = `0193…a1` |
| Середа, після свіжого імпорту | той самий текст тепер має ID `0193…f7` | без змін (випущені файли ніколи не змінюються) | пошук повертає `0193…f7`; жодна мітка не збігається; оцінка 0 |

**Прихований факт.** ID фрагмента створюється, коли фрагмент зберігають. Свіжий імпорт створює нові ID для того самого тексту, тож ID нічого не каже про те, який це був текст. Випущений набір не може підлаштуватися, бо випущена версія ніколи не змінюється (M10-T01).

**Наскільки це погано тут.** Після будь-якого повторного імпорту всі оцінки впали б до нуля, і ніхто не відрізнив би це від справжньої помилки пошуку.

**Виправлення.** M10-T01 уже змусив набір називати кожен фрагмент через `EvidenceReference` — маленьке заморожене значення з шляхом документа й шляхом заголовків. Оцінювач нічого не перекладає: той, хто запускає пошук (раннер у M10-T11), перетворює кожен повернений фрагмент на `EvidenceReference`, а оцінювач порівнює посилання. Два посилання рівні, коли рівні обидва поля, тож посилання, створене в середу, дорівнює тому, що випустили у вівторок.

```python
# Was (imagined): labels by database ID.
relevant = {chunk_id_from_tuesday}
found = returned_chunk.chunk_id in relevant  # False after a re-import

# Became: labels by what a person can find again.
EvidenceReference("public/leave.md", "Leave > Days") == EvidenceReference(
    "public/leave.md", "Leave > Days"
)  # True, whichever import made the Chunk
```

Кожен релевантний фрагмент важить однаково (gain 1), бо набір записує лише «очікується» чи «не очікується», а не «дуже релевантний» проти «трохи релевантного». Для градацій потрібна нова версія набору з новим полем.

Аналогія: шукати книжку в бібліотеці за назвою й полицею, а не за наліпкою зі штрихкодом. Перемаркуйте бібліотеку — і всі штрихкоди зміняться, але назва й полиця все одно знайдуть книжку.

### 2. Три оцінки на одному іграшковому ранжуванні

Три оцінки відповідають на різні питання про одне й те саме ранжування. Цей блок рахує їх вручну, щоб числа в тестах не здавалися магією.

**Ситуація.** Кейс із розділу «Що ви зробите»: релевантні фрагменти A і B; пошук повертає X, A, Y, B. Спершу оцінювач знаходить місце кожного релевантного фрагмента: A на 2, B на 4. Цих місць, `(2, 4)`, достатньо для всіх трьох оцінок.

**Recall@k** рахує, скільки місць не гірші за k, і ділить на кількість релевантних фрагментів. При k = 3 рахується лише місце 2: 1/2.

**Reciprocal rank** — це 1, поділена на найкраще місце: 1/2. Якби нічого не знайшлося, було б 0.

**nDCG@k** дає кожному знайденому фрагменту вагу, яка зменшується з місцем: 1 / log2(місце + 1).

| Місце | Вага 1 / log2(місце + 1) |
|---|---|
| 1 | 1 / log2(2) = 1 |
| 2 | 1 / log2(3) = 0.6309 |
| 3 | 1 / log2(4) = 0.5 |
| 4 | 1 / log2(5) = 0.4307 |

Додайте ваги релевантних фрагментів, знайдених у топ-k. Потім поділіть на найкращу суму, яку міг би отримати цей кейс: його релевантні фрагменти на місцях 1, 2 і так далі. Для двох релевантних фрагментів найкраща сума — 1 + 0.6309 = 1.6309.

| k | Знайдені ваги | Поділено на найкращу | nDCG@k |
|---|---|---|---|
| 1 | немає | 0 / 1 (найкраще для одного місця — 1) | 0 |
| 3 | 0.6309 (A) | 0.6309 / 1.6309 | 0.3869 |
| 5 | 0.6309 + 0.4307 | 1.0616 / 1.6309 | 0.6509 |

**Прихований факт.** Recall не зважає на порядок усередині топ-k: A на місці 1 чи на місці 3 дає однаковий Recall@3. nDCG на порядок зважає. Тому звітують обидві: зміна, яка переносить правильний фрагмент з місця 3 на місце 1, видна в nDCG і MRR, а не в Recall@3.

**Одна чесна межа.** Коли в кейсу більше релевантних фрагментів, ніж k, Recall@k не може досягти 1: два релевантні фрагменти й k = 1 дають щонайбільше 1/2. nDCG@k усе ще може досягти 1, бо її найкраща сума рахує лише k місць. Обидва визначення стандартні; документація про це каже, і тест це фіксує.

Recall і reciprocal rank лишаються точними дробами, як у M05-T08 (`retrieval/ranking_metrics.py`), тож два запуски з однаковими місцями дають точно рівні числа. nDCG потребує логарифма, тож це float. Його сумують через `math.fsum`, який округлює один раз наприкінці, тож порядок доданків ніколи не змінює результат.

### 3. Фрагмент, повернений двічі, рахується один раз, а фрагмент без імені все одно займає місце

Справжнє ранжування може містити два фрагменти з однаковим іменем і фрагменти зовсім без імені. Цей блок показує обидва випадки і чому місця мають лишатися чесними.

**Ситуація.** Розбиття на фрагменти ділить довгий розділ на кілька фрагментів, і кожен шматок зберігає шлях заголовків розділу. Тож пошук може повернути два фрагменти, обидва з `public/leave.md` + `Leave > Days`. А фрагмент без заголовка над ним узагалі не можна назвати через `EvidenceReference`; раннер передає його як `None`.

**Що йде не так при наївному підрахунку.** Візьміть кейс, що очікує A і B, і ранжування A, A, B:

| Правило | Зараховані місця | Recall@2 | Reciprocal rank |
|---|---|---|---|
| рахувати кожну копію | A на 1, A на 2, B на 3 | 2/2, хоча B немає в топ-2 | 1 |
| перемагає остання копія | A на 2, B на 3 | 1/2 | 1/2, хоча A був верхнім результатом |
| **перемагає перша копія** (обрано) | A на 1, B на 3 | 1/2 | 1 |

Підрахунок кожної копії ще й може підняти nDCG вище 1.

А щодо `None`: якби раннер просто викидав безіменні фрагменти, ранжування `None, None, A` стало б `A`, і A перестрибнув би з місця 3 на місце 1.

**Прихований факт.** Оцінки бачать лише місця. Усе, що зсуває чи дублює місце, змінює оцінку, хоча пошук не змінився.

**Виправлення.** Оцінювач проходить ранжування один раз, нумеруючи кожен елемент з 1, включно з `None`, і запам'ятовує лише перше місце кожного посилання:

```python
first: dict[EvidenceReference, int] = {}
for position, reference in enumerate(_ranking(case.case_id, ranking), start=1):
    if reference is not None:
        first.setdefault(reference, position)
```

`setdefault` зберігає значення лише тоді, коли ключ новий, тож пізніша копія нічого не змінює. Як другий захист, `ndcg_at` відмовляє, коли два релевантні фрагменти стоять на одному місці, бо це підняло б nDCG вище 1.

Аналогія: результати забігу. Бігуна, який перетнув фініш двічі, ставлять на місце першого перетину, а бігун без номера все одно відсуває всіх за собою на місце нижче.

### 4. Кейс без відповіді не має оцінки пошуку, а порожній зріз не має оцінки взагалі

Деякі кейси нічого не очікують, а деякі зрізи не містять жодного кейсу. Цей блок показує, чому «немає оцінки» не можна перетворювати на 0 чи 1.

**Ситуація.** M10-T04 генерує кейси `unanswerable`: у корпусі немає відповіді, тож `expected_evidence` порожній. Припустімо, у запуску три кейси: два з відповіддю з reciprocal rank 1 і 1/3, і один без відповіді.

| Правило для кейсу без відповіді | MRR запуску | Що це стверджує |
|---|---|---|
| ставити 0 | (1 + 1/3 + 0) / 3 = 4/9 | пошук погіршився, бо в наборі побільшало кейсів без відповіді |
| ставити 1 | (1 + 1/3 + 1) / 3 = 7/9 | пошук покращився з тієї самої причини |
| **не враховувати** (обрано) | (1 + 1/3) / 2 = 2/3 | рахуються лише кейси, де є що знайти |

**Прихований факт.** Recall — це «знайдено поділити на релевантні». Коли релевантних фрагментів нуль, виходить 0 / 0: не 0 і не 1, а просто невизначено. Наявний `recall_at` саме тому відмовляє на порожньому списку. Чи правильно система каже «я не знаю» — це питання до Відповіді (утримання від відповіді, M10-T07), а не до пошуку.

Те саме зі зрізом. Сьогодні у випущеному наборі 3 кейси, тож більшість зрізів, наприклад `kind:injection`, не містять жодного. Якби порожній зріз звітував 0, перевірка регресій у M10-T13 порівняла б 0 з базовим рівнем і побачила падіння, якого не було.

**Виправлення.**

| Вхід | Результат |
|---|---|
| кейс без відповіді | `ranks == ()`, `recall == ()`, `reciprocal_rank is None`, `ndcg == ()`; рахується в `cases` своїх зрізів, але не в `scored` |
| кейс з відповіддю, порожнє ранжування | 0 скрізь: пошук справді нічого не знайшов |
| зріз без жодного оціненого кейсу | `recall == ()`, `mrr is None`, `ndcg == ()`, `scored == 0` |

Кейс без відповіді не має мови доказів, тож не входить у жоден зріз `direction:`.

### 5. Зрізи: той самий список у кожному запуску, один поділ на запуск

Загальне середнє приховує, де пошук слабкий. Цей блок показує справжній приклад із цього проєкту і правила, які роблять числа зрізів порівнюваними.

**Ситуація.** У M05-T08 щільний пошук (dense search) отримав MRR 0.866 за всіма кейсами. Зрізи розповіли іншу історію: `en->uk` 0.625 і `uk->en` 0.533. Загальне число виглядало добре, а слабким місцем були міжмовні Питання.

**Правило 1: завжди ті самі 18 зрізів, у тому самому порядку.** `SLICES` — фіксований кортеж: `all`; `question:en` і `question:uk`; чотири напрямки `en->en`, `en->uk`, `uk->en`, `uk->uk`; п'ять класів запитів; три рівні складності; три види кейсів. Порожні зрізи лишаються у звіті (блок 4). Тож два звіти завжди збігаються рядок у рядок, і зріз не може тихо зникнути між запусками.

**Правило 2: зріз — це звичайне середнє за його оціненими кейсами** (кожен кейс рахується один раз). Він також звітує, скільки кейсів містить (`cases`) і скільки оцінено (`scored`), щоб читач бачив, що `kind:permission` тримається на двох кейсах, і не довіряв йому надто.

**Правило 3: один поділ (split) на запуск.** Поділ `dev` — для налаштування; `test` відкладено (M10-T05). Ось що робить усереднення обох (числа для ілюстрації):

| Момент | Що ви робите | Що показує змішане число |
|---|---|---|
| Тиждень 1 | міряєте dev + test разом: MRR 0.70 | — |
| Тиждень 2 | налаштовуєте пошук, дивлячись на кейси dev | dev зростає до 0.90, test лишається 0.70 |
| Звіт тижня 2 | змішаний MRR 0.80 | «пошук покращився на 0.10», хоча відкладені кейси не зрушили |

Тому `score_run` відмовляє на кейсах з обох поділів через `MixedSplits`, а результат записує, який поділ оцінено.

Аналогія: шкільний табель. Одна середня оцінка ховає провальний предмет, тож табель перелічує кожен предмет, завжди в тому самому порядку, і ніколи не змішує пробну контрольну з підсумковим іспитом.

### 6. Ворожий вхід: що знайшла змагальна перевірка

Перед написанням цього посібника прототип атакував незалежний рецензент. Він не знайшов жодної хибної оцінки, але знайшов входи, які закінчувалися нетипізованою помилкою або витоком підкинутого маркера. Цей блок показує головну знахідку, а потім коротко решту.

**Головна знахідка: довжина, яка бреше.** Перша версія приймала будь-яку `Sequence` як ранжування, перевіряла `len(ranking) <= 1000`, а потім ще раз проходила ранжування, щоб його оцінити.

| Крок | Перша версія | Що сталося насправді |
|---|---|---|
| 1 | `len(ranking)` | підклас list відповів 1 |
| 2 | перевірка межі проходить | — |
| 3 | прохід для оцінювання | вийшло 2 000 001 елемент; межа нічого не значила |

Справжній `range(10**20)` теж ламав `len()` з `OverflowError`, а не з типізованою помилкою.

**Прихований факт.** `len()`, `==` і `hash()` викликають методи самого об'єкта. Для звичайних `list`, `tuple`, `str` або dataclass з них відповідає власний код Python. Для будь-якого підкласу відповідає код підкласу, і він може сказати що завгодно.

**Виправлення, було і стало:**

```python
# Was: any Sequence, walked twice.
if len(ranking) > MAX_RANKING: ...
for position, reference in enumerate(ranking, start=1): ...

# Became: exactly a list or tuple, copied once, then only the copy is used.
if type(ranking) not in (list, tuple):
    raise InvalidRanking(...)
items = tuple(ranking)
```

Інші знахідки й що ми робимо тепер:

- **Змінений кейс.** Заморожений `EvaluationCase` усе ще можна змінити через `object.__setattr__`, наприклад, вписати два однакові очікувані посилання, через що `ndcg_at` кидав помилку власного типу. Тепер `_check_case` перевіряє кожне поле, яке читає оцінювач, і кидає `InvalidCase`.
- **Змінене посилання.** Заголовок, замінений об'єктом, чий `hash()` кидає виняток, ламав оцінювач і повторював повідомлення об'єкта. Тепер посилання рахується лише тоді, коли обидва його поля — саме `str`.
- **`relevant_ranks` пропускав перевірку кейсу.** Він публічний, тож тепер перевіряє кейс сам.
- **Дивні ключі `rankings`.** Підклас `str`, рівний усьому, міг стати в пару з будь-яким кейсом. Тепер `rankings` має бути саме `dict` з ключами саме `str`.

Кожна знахідка має регресійний тест у кроці 7, і кожен з цих тестів не проходив на першій версії.

### 7. Інваріант, очікувана відмова і відповідальні

Завдання просить сформулювати їх до редагування. Ось вони для цього уроку, щоб у кроці 1 ви могли звірити свою версію.

- **Інваріант.** Для одного поділу випущеного набору й одного ранжування на кейс оцінки залежать лише від місць очікуваних посилань: ті самі ранжування завжди дають ті самі числа, кожна оцінка лежить між 0 і 1, а кожен звіт має ті самі 18 зрізів у тому самому порядку.
- **Очікувана відмова.** Помилка того, хто викликає: бракує ранжування, кейси з обох поділів, ранжування не є list чи tuple. Кожна кидає підклас `RetrievalScoringError`, який називає лише ID кейсів і кількості.
- **Повтори.** Немає. Оцінювач — чиста функція: без мережі, бази даних і годинника. Невдалий виклик нічого не змінює, і його просто викликають знову з виправленим входом.
- **Авторизація.** Не тут. Хто що може бачити, забезпечує пошук (M07), а раннер (M10-T11) шукає від імені читача кожного кейсу. Заборонений фрагмент у ранжуванні не змінює цих оцінок; рахувати витоки — робота метрики безпеки (M10-T08 і M10-T13). Це відоме обмеження, і документація про нього каже.

## Крок 1 — Прочитати й спрогнозувати

**У цьому кроці коду немає.** Ви читаєте код, на який спирається урок, і записуєте свої очікування, щоб потім порівняти.

Прочитайте в такому порядку:

- `src/knowledge_service/retrieval/ranking_metrics.py`: `recall_at`, `reciprocal_rank`, `mean` і приватну `_check_ranks`. Поруч із ними ви додасте `ndcg_at`.
- `src/knowledge_service/evaluation_datasets.py`: `EvidenceReference` і `EvaluationCase`, особливо `expected_evidence`, `split`, `direction` і `_check_answerability`.
- `score_slices` у `src/knowledge_service/retrieval/evaluation_dataset.py`: код зрізів з M05 для двомовного початкового набору. Новий модуль робить ту саму роботу для випущених наборів, з nDCG, поведінкою на порожньому вході й більшою кількістю зрізів.

Потім запишіть у чернетку для файлу доказів:

1. Інваріант, очікувану відмову й відповідальних своїми словами (звірте з блоком 7).
2. Свій прогноз: для релевантних A і B та ранжування B, X, A — які Recall@1, Recall@3, reciprocal rank і nDCG@3? (Відповідь у кінці кроку 3.)

**Перевірка:** ви можете пояснити, чому кейс без відповіді не враховують у середньому, а не ставлять йому 0.

## Крок 2 — Додати nDCG до метрик ранжування

**Крок із кодом.** Ви додаєте `ndcg_at` до модуля, де вже є Recall@k і reciprocal rank.

**Простими словами.** Ця функція бере місця, де знайшлися релевантні фрагменти кейсу, і поріг, і повертає оцінку nDCG з блоку 2. Вона відмовляє на тому самому поганому вході, що й сусіди, плюс коли два релевантні фрагменти претендують на одне місце. Після цього кроку всі три оцінки живуть в одному маленькому модулі.

| Що змінюється | Чому |
|---|---|
| docstring модуля описує nDCG і чому це float | контракт модуля лишається в одному місці |
| `import math` | `log2` і `fsum` |
| `_check_cutoff`, спільна для `recall_at` і `ndcg_at` | одне правило для k замість двох копій |
| `ndcg_at` | нова оцінка |
| `_weight` | 1 / log2(місце + 1) в одному місці |

Замініть `src/knowledge_service/retrieval/ranking_metrics.py` на:

```python
"""Recall@k, MRR, and nDCG@k: how well one ranked list found the relevant Chunks.

All three scores start from the same input: for one case, the rank of each
relevant Chunk in the list a search returned, counted from 1, or None when
the Chunk was not returned at all.

- **Recall@k** is the share of a case's relevant Chunks found in the top
  `k`. A case with two relevant Chunks, ranked 1 and missed, has Recall@5
  of 1/2.
- **Reciprocal rank** is 1 divided by the rank of the first relevant Chunk,
  or 0 when none was found. Ranked 1 gives 1, ranked 4 gives 1/4. The mean
  over many cases is the MRR (mean reciprocal rank).
- **nDCG@k** gives each relevant Chunk found in the top `k` the weight
  1 / log2(rank + 1), so rank 1 is worth 1 and rank 3 is worth 0.5, then
  divides by the best weight the case could get: its relevant Chunks at
  ranks 1, 2, 3, and so on. Ranks 2 and 4 of two relevant Chunks give
  (0.631 + 0.431) / (1 + 0.631) = 0.651 at k = 5.

Recall and the reciprocal rank are exact fractions, so two runs with equal
ranks always give equal scores, and a mean never drifts in the last digit.
nDCG needs a logarithm, so it is a float, summed with `math.fsum`, whose
result does not depend on the order of the terms. Bad input raises
`InvalidMetricInput`, whose message never repeats a value.
"""

import math
from collections.abc import Sequence
from fractions import Fraction
from typing import cast


class InvalidMetricInput(ValueError):
    """A rank list or a cut-off breaks the rules of the metric."""


def recall_at(ranks: Sequence[int | None], k: int) -> Fraction:
    """Return the share of relevant Chunks ranked at `k` or better."""
    _check_ranks(ranks)
    _check_cutoff(k)
    found = sum(1 for rank in ranks if rank is not None and rank <= k)
    return Fraction(found, len(ranks))


def reciprocal_rank(ranks: Sequence[int | None]) -> Fraction:
    """Return 1 / the best rank of a relevant Chunk, or 0 if none was found."""
    _check_ranks(ranks)
    found = [rank for rank in ranks if rank is not None]
    return Fraction(1, min(found)) if found else Fraction(0)


def ndcg_at(ranks: Sequence[int | None], k: int) -> float:
    """Return nDCG@k: the found relevant Chunks, weighted by how high they rank."""
    _check_ranks(ranks)
    _check_cutoff(k)
    found = [rank for rank in ranks if rank is not None]
    # Two Chunks cannot share one rank; if they did, nDCG could pass 1.
    if len(set(found)) != len(found):
        raise InvalidMetricInput("two relevant Chunks cannot share a rank")
    gained = math.fsum(_weight(rank) for rank in found if rank <= k)
    best = math.fsum(_weight(rank) for rank in range(1, min(k, len(ranks)) + 1))
    return gained / best


def mean(scores: Sequence[Fraction]) -> Fraction:
    """Return the exact average of one score over several cases."""
    # Checked at run time too, because a caller may pass any object.
    if isinstance(scores, (str, bytes)) or not isinstance(
        cast(object, scores), Sequence
    ):
        raise InvalidMetricInput("scores must be a sequence of fractions")
    if not scores:
        raise InvalidMetricInput("a mean needs at least one score")
    if any(type(score) is not Fraction for score in scores):
        raise InvalidMetricInput("every score must be a Fraction")
    return sum(scores, Fraction(0)) / len(scores)


def _weight(rank: int) -> float:
    return 1 / math.log2(rank + 1)


def _check_cutoff(k: int) -> None:
    # bool is an int, so `True` would otherwise pass as a cut-off of 1.
    if type(k) is not int or k < 1:
        raise InvalidMetricInput("k must be a positive int")


def _check_ranks(ranks: Sequence[int | None]) -> None:
    # A string is a sequence too, of characters, not ranks.
    if isinstance(ranks, (str, bytes)) or not isinstance(cast(object, ranks), Sequence):
        raise InvalidMetricInput("ranks must be a sequence")
    if not ranks:
        raise InvalidMetricInput("a case needs at least one relevant Chunk")
    for rank in ranks:
        if rank is not None and (type(rank) is not int or rank < 1):
            raise InvalidMetricInput("a rank must be None or an int from 1")
```

Дві деталі. Найкраща сума бере `min(k, len(ranks))` місць: кейс із 2 релевантними фрагментами не може бути кращим за місця 1 і 2, а при k = 1 — кращим за місце 1. А `found` не містить `None`, тож `set(found)` порівнює лише справжні місця.

**Перевірка:** `uv run python -c "from knowledge_service.retrieval.ranking_metrics import ndcg_at; print(round(ndcg_at((2, 4), 5), 4))"` друкує `0.6509`.

## Крок 3 — Протестувати nDCG на порахованих вручну значеннях

**Крок із кодом.** Ви додаєте тести nDCG до наявного файлу тестів.

**Простими словами.** Ці тести дають функції місця, які можна порахувати на папері, і порівнюють результат із порахованим числом. Потім три тести властивостей кидають у неї багато випадкових списків місць і перевіряють правила, які мають виконуватися завжди: оцінка лишається між 0 і 1, вона більша за 0 саме тоді, коли щось знайдено в топ-k, а ідеальний порядок завжди дає 1.

| Тест | Що він фіксує |
|---|---|
| `test_ndcg_weights_each_found_chunk_by_its_rank` | одинадцять порахованих вручну випадків, включно з межею `(1, 3)` при k = 1 з блоку 2 |
| `test_ranks_2_and_4_give_the_documented_ndcg` | 0.651, обіцяне в docstring |
| `test_a_bad_rank_list_is_refused_by_ndcg` | старі погані входи плюс два фрагменти на одному місці |
| `test_a_bad_cutoff_is_refused_by_ndcg` | 0, від'ємне, `True`, float, `None` |
| три тести властивостей | 0..1, збігається з Recall щодо «щось знайдено», ідеальний порядок дає 1 |

`W1`–`W4` — ваги з таблиці блоку 2. Тести порівнюють float через `math.isclose(..., rel_tol=1e-12)`, бо 0.6309… не можна записати точно.

Замініть `tests/test_ranking_metrics.py` на:

```python
"""Recall@k, MRR, and nDCG@k from the ranks of relevant Chunks."""

import math
from fractions import Fraction

import pytest
from hypothesis import given
from hypothesis import strategies as st

from knowledge_service.retrieval.ranking_metrics import (
    InvalidMetricInput,
    mean,
    ndcg_at,
    recall_at,
    reciprocal_rank,
)

ranks_lists = st.lists(
    st.one_of(st.none(), st.integers(min_value=1, max_value=50)),
    min_size=1,
    max_size=6,
)


@pytest.mark.parametrize(
    ("ranks", "k", "expected"),
    [
        ((1,), 1, Fraction(1)),
        ((2,), 1, Fraction(0)),
        ((2,), 5, Fraction(1)),
        ((None,), 10, Fraction(0)),
        ((1, None), 5, Fraction(1, 2)),
        ((3, 7), 5, Fraction(1, 2)),
        ((3, 7), 10, Fraction(1)),
    ],
)
def test_recall_counts_the_relevant_chunks_in_the_top_k(
    ranks: tuple[int | None, ...], k: int, expected: Fraction
) -> None:
    assert recall_at(ranks, k) == expected


@pytest.mark.parametrize(
    ("ranks", "expected"),
    [
        ((1,), Fraction(1)),
        ((4,), Fraction(1, 4)),
        ((None,), Fraction(0)),
        ((None, 3, 2), Fraction(1, 2)),
    ],
)
def test_reciprocal_rank_uses_the_best_relevant_rank(
    ranks: tuple[int | None, ...], expected: Fraction
) -> None:
    assert reciprocal_rank(ranks) == expected


def test_the_mean_is_exact() -> None:
    scores = [Fraction(1), Fraction(1, 3), Fraction(0)]

    assert mean(scores) == Fraction(4, 9)


@pytest.mark.parametrize(
    "ranks",
    [(), (0,), (-1,), (True,), (1.0,), ("1",), "12", None],
)
def test_a_bad_rank_list_is_refused(ranks: object) -> None:
    with pytest.raises(InvalidMetricInput):
        recall_at(ranks, 5)  # pyright: ignore[reportArgumentType]
    with pytest.raises(InvalidMetricInput):
        reciprocal_rank(ranks)  # pyright: ignore[reportArgumentType]


@pytest.mark.parametrize("k", [0, -3, True, 2.0, None])
def test_a_bad_cutoff_is_refused(k: object) -> None:
    with pytest.raises(InvalidMetricInput):
        recall_at((1,), k)  # pyright: ignore[reportArgumentType]


@pytest.mark.parametrize("scores", [[], [0.5], [1], "ab", None])
def test_a_bad_list_of_scores_is_refused(scores: object) -> None:
    with pytest.raises(InvalidMetricInput):
        mean(scores)  # pyright: ignore[reportArgumentType]


@given(ranks=ranks_lists, k=st.integers(min_value=1, max_value=60))
def test_recall_stays_between_zero_and_one_and_grows_with_k(
    ranks: list[int | None], k: int
) -> None:
    recall = recall_at(ranks, k)

    assert Fraction(0) <= recall <= Fraction(1)
    assert recall_at(ranks, k + 1) >= recall


@given(ranks=ranks_lists, k=st.integers(min_value=1, max_value=60))
def test_a_found_chunk_in_the_top_k_shows_in_both_scores(
    ranks: list[int | None], k: int
) -> None:
    # Recall@k is above 0 exactly when the best rank is k or better, which
    # is exactly when the reciprocal rank is at least 1/k.
    assert (recall_at(ranks, k) > 0) == (reciprocal_rank(ranks) >= Fraction(1, k))


# 1 / log2(rank + 1) for ranks 1 to 4, written out by hand.
W1, W2, W3, W4 = 1.0, 1 / math.log2(3), 0.5, 1 / math.log2(5)


@pytest.mark.parametrize(
    ("ranks", "k", "expected"),
    [
        ((1,), 1, 1.0),
        ((2,), 1, 0.0),
        ((2,), 5, W2),
        ((3,), 5, W3),
        ((None,), 10, 0.0),
        ((1, 2), 5, 1.0),
        ((2, 1), 5, 1.0),
        ((2, 4), 3, W2 / (W1 + W2)),
        ((2, 4), 5, (W2 + W4) / (W1 + W2)),
        ((1, None), 5, W1 / (W1 + W2)),
        # Two relevant Chunks but k = 1: the best possible is one at rank 1.
        ((1, 3), 1, 1.0),
    ],
)
def test_ndcg_weights_each_found_chunk_by_its_rank(
    ranks: tuple[int | None, ...], k: int, expected: float
) -> None:
    assert math.isclose(ndcg_at(ranks, k), expected, rel_tol=1e-12)


def test_ranks_2_and_4_give_the_documented_ndcg() -> None:
    assert round(ndcg_at((2, 4), 5), 3) == 0.651


@pytest.mark.parametrize(
    "ranks",
    [(), (0,), (-1,), (True,), (1.0,), ("1",), "12", None, (1, 1), (2, None, 2)],
)
def test_a_bad_rank_list_is_refused_by_ndcg(ranks: object) -> None:
    with pytest.raises(InvalidMetricInput):
        ndcg_at(ranks, 5)  # pyright: ignore[reportArgumentType]


@pytest.mark.parametrize("k", [0, -3, True, 2.0, None])
def test_a_bad_cutoff_is_refused_by_ndcg(k: object) -> None:
    with pytest.raises(InvalidMetricInput):
        ndcg_at((1,), k)  # pyright: ignore[reportArgumentType]


distinct_ranks = st.lists(
    st.one_of(st.none(), st.integers(min_value=1, max_value=50)),
    min_size=1,
    max_size=6,
).filter(
    lambda ranks: (
        len({r for r in ranks if r is not None})
        == len([r for r in ranks if r is not None])
    )
)


@given(ranks=distinct_ranks, k=st.integers(min_value=1, max_value=60))
def test_ndcg_stays_between_zero_and_one(ranks: list[int | None], k: int) -> None:
    assert 0.0 <= ndcg_at(ranks, k) <= 1.0 + 1e-12


@given(ranks=distinct_ranks, k=st.integers(min_value=1, max_value=60))
def test_ndcg_is_above_zero_exactly_when_recall_is(
    ranks: list[int | None], k: int
) -> None:
    assert (ndcg_at(ranks, k) > 0) == (recall_at(ranks, k) > 0)


@given(ranks=distinct_ranks, k=st.integers(min_value=1, max_value=60))
def test_ndcg_is_one_when_the_top_ranks_hold_the_relevant_chunks(
    ranks: list[int | None], k: int
) -> None:
    perfect = list(range(1, len(ranks) + 1))

    assert math.isclose(ndcg_at(perfect, k), 1.0, rel_tol=1e-12)
```

**Перевірка:** `uv run pytest tests/test_ranking_metrics.py -q` друкує `62 passed`.

Відповідь на прогноз з кроку 1: ранжування B, X, A дає місця A = 3, B = 1. Recall@1 = 1/2, Recall@3 = 1, reciprocal rank = 1, nDCG@3 = (1 + 0.5) / (1 + 0.6309) = 0.9197.

## Крок 4 — Почати новий модуль: контракт, помилки й значення результатів

**Крок із кодом.** Ви створюєте `src/knowledge_service/evaluation_retrieval_metrics.py` і пишете його першу третину: docstring, константи, типи помилок і три значення результатів.

**Простими словами.** Ця частина каже, що модуль обіцяє і що він повертає. Кейс отримує запис оцінки з його місцями й трьома оцінками. Зріз отримує запис зі своїми середніми й кількістю кейсів. Запуск отримує обидва списки плюс який поділ і які пороги використано.

| Ім'я | Що містить чи означає |
|---|---|
| `CUTOFFS` | `(1, 3, 5, 10)`, ті самі пороги, що в M05 |
| `MAX_RANKING` | 1 000: найдовше ранжування й найбільший поріг |
| `SLICES` | 18 назв зрізів у фіксованому порядку (блок 5) |
| `Ranking` | тип одного ранжування: посилання й `None` |
| `RetrievalScoringError` | батьківський клас усіх помилок тут, `ValueError` |
| `InvalidRanking`, `InvalidCutoffs`, `InvalidCase`, `RankingMismatch`, `MixedSplits` | по одному типу на кожен вид помилки того, хто викликає |
| `CaseScore` | `ranks`, `recall` і `ndcg` як пари `(k, value)`, `reciprocal_rank`; `scored` хибне для кейсу без відповіді |
| `SliceScore` | `cases`, `scored`, середні `recall`, `mrr`, середні `ndcg`; порожні чи `None`, коли нічого не оцінено |
| `RetrievalScores` | `split`, `cutoffs`, кожен `CaseScore`, кожен `SliceScore` |

Оцінки зберігаються як пари `(k, value)` у кортежі, а не в словнику, щоб заморожені значення лишалися хешованими й зберігали порядок порогів.

Створіть `src/knowledge_service/evaluation_retrieval_metrics.py` з таким вмістом:

```python
"""Retrieval scores for a released Evaluation Dataset: Recall@k, MRR, nDCG@k.

A caller searches every case of one split and hands over, per case ID, the
ranking the search returned: each returned Chunk named by its Document path
and heading path (`EvidenceReference`), or None for a Chunk no reference
can name. This module turns the rankings into scores.

What a caller can rely on:

- **Stable labels.** A Chunk is relevant when the case's
  `expected_evidence` names it. The label comes from the released dataset
  and is matched by path and heading, never by Chunk ID, so re-ingesting
  the corpus keeps every label. Every relevant Chunk has the same weight:
  the dataset records no grades.
- **Counted once.** A reference that appears twice in a ranking counts at
  its first position; the later copy fills a place but finds nothing new.
  A None fills a place too, so no position shifts.
- **Empty behaviour.** A case with no expected evidence (an unanswerable
  case) has no retrieval score: it is counted in its slices but left out
  of every mean. A slice with no scored case has no scores, never 0. An
  empty ranking for an answerable case scores 0 everywhere.
- **Per slice.** `score_run` scores every case, then the same slices in
  the same order on every run: all cases, each question language, each
  language direction, each query class, each difficulty, and each kind.
  A slice is the plain mean over its scored cases.
- **One split.** A run scores `dev` or `test`, never both.
- **Plain input only.** Cases and each ranking must be a `list` or a
  `tuple`, and the rankings a `dict` keyed by `str` case IDs. Every case
  is checked again before it is scored, because only checked values can
  promise that a hash, an equality, or a length tells the truth.
- **Typed and quiet.** Bad input raises a `RetrievalScoringError`, whose
  messages name case IDs and counts, never a Question or a heading.
"""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from typing import cast

from knowledge_service.evaluation_datasets import (
    CaseKind,
    Difficulty,
    EvaluationCase,
    EvidenceReference,
    QueryClass,
    Split,
)
from knowledge_service.language import Language
from knowledge_service.retrieval.ranking_metrics import (
    mean,
    ndcg_at,
    recall_at,
    reciprocal_rank,
)

CUTOFFS = (1, 3, 5, 10)
# The longest ranking scored; a search returning more is a caller's bug.
MAX_RANKING = 1000

_LANGUAGES = (Language.ENGLISH, Language.UKRAINIAN)
# Every run reports these slices in this order, empty ones included, so two
# reports always line up row by row.
SLICES = (
    "all",
    *(f"question:{asked}" for asked in _LANGUAGES),
    *(f"direction:{asked}->{found}" for asked in _LANGUAGES for found in _LANGUAGES),
    *(f"class:{value}" for value in QueryClass),
    *(f"difficulty:{value}" for value in Difficulty),
    *(f"kind:{value}" for value in CaseKind),
)

Ranking = Sequence[EvidenceReference | None]


class RetrievalScoringError(ValueError):
    """Rankings, cut-offs, or cases cannot be scored."""


class InvalidRanking(RetrievalScoringError):
    """A ranking is not a list of references and Nones, or is too long."""


class InvalidCutoffs(RetrievalScoringError):
    """The cut-offs are not increasing positive ints."""


class InvalidCase(RetrievalScoringError):
    """A case is not an EvaluationCase as the dataset loader builds it."""


class RankingMismatch(RetrievalScoringError):
    """The cases and the rankings do not pair up one to one."""


class MixedSplits(RetrievalScoringError):
    """The cases of one run come from both `dev` and `test`."""


@dataclass(frozen=True, slots=True)
class CaseScore:
    """The scores of one case.

    `ranks` holds, for each expected reference in the case's order, its
    first position in the ranking, or None when it is missing. A case with
    no expected evidence is not scored: `recall` and `ndcg` are empty and
    `reciprocal_rank` is None.
    """

    case_id: str
    ranks: tuple[int | None, ...]
    recall: tuple[tuple[int, Fraction], ...]
    reciprocal_rank: Fraction | None
    ndcg: tuple[tuple[int, float], ...]

    @property
    def scored(self) -> bool:
        """True when the case expects evidence, so it has scores."""
        return bool(self.ranks)


@dataclass(frozen=True, slots=True)
class SliceScore:
    """The mean scores over the scored cases of one slice.

    `cases` counts every case in the slice, `scored` only those with
    expected evidence. With no scored case, `recall` and `ndcg` are empty
    and `mrr` is None.
    """

    name: str
    cases: int
    scored: int
    recall: tuple[tuple[int, Fraction], ...]
    mrr: Fraction | None
    ndcg: tuple[tuple[int, float], ...]


@dataclass(frozen=True, slots=True)
class RetrievalScores:
    """Every case's scores and every slice's means for one run of one split."""

    split: Split
    cutoffs: tuple[int, ...]
    cases: tuple[CaseScore, ...]
    slices: tuple[SliceScore, ...]
```

**Перевірка:** `uv run python -c "from knowledge_service.evaluation_retrieval_metrics import SLICES; print(len(SLICES))"` друкує `18`.

## Крок 5 — Оцінити один кейс, потім цілий запуск

**Крок із кодом.** Ви дописуєте функції оцінювання в новий модуль.

**Простими словами.** Спершу оцінювач знаходить, де кожен очікуваний фрагмент уперше з'являється в ранжуванні. З цих місць він рахує три оцінки на кожному порозі, або жодної, коли кейс нічого не очікує. Для цілого запуску він перевіряє вхід, оцінює кожен кейс, розкладає кожен кейс по його зрізах і усереднює кожен зріз за кейсами, які мають оцінки.

| Функція | Що робить |
|---|---|
| `relevant_ranks` | перше місце кожного очікуваного посилання, `None`, коли його немає (блок 3) |
| `score_case` | три оцінки на кожному порозі; порожній `CaseScore` для кейсу без відповіді (блок 4) |
| `score_run` | перевіряє пороги, кейси, поділ і пари; оцінює кожен кейс; будує всі 18 зрізів |
| `_slice` | звичайне середнє за оціненими кейсами; `mean` для точних дробів, `math.fsum` для nDCG |
| `_memberships` | назви зрізів, до яких належить кейс; без `direction:` для кейсу без відповіді |

`score_run` працює з `checked` — власною копією кейсів у кортежі, тож кейси не можуть змінитися між перевірками й оцінюванням. `cast(Fraction, ...)` у `_slice` лише каже перевірці типів те, що й так правда: оцінений кейс завжди має reciprocal rank.

Допишіть у `src/knowledge_service/evaluation_retrieval_metrics.py`, залишивши два порожні рядки після `RetrievalScores`:

```python
def relevant_ranks(case: EvaluationCase, ranking: Ranking) -> tuple[int | None, ...]:
    """Return where each expected reference first appears, counted from 1."""
    _check_case(case)
    first: dict[EvidenceReference, int] = {}
    for position, reference in enumerate(_ranking(case.case_id, ranking), start=1):
        if reference is not None:
            first.setdefault(reference, position)
    return tuple(first.get(reference) for reference in case.expected_evidence)


def score_case(
    case: EvaluationCase, ranking: Ranking, cutoffs: tuple[int, ...] = CUTOFFS
) -> CaseScore:
    """Score one case's ranking at every cut-off."""
    _check_cutoffs(cutoffs)
    ranks = relevant_ranks(case, ranking)
    if not ranks:
        return CaseScore(case.case_id, (), (), None, ())
    return CaseScore(
        case_id=case.case_id,
        ranks=ranks,
        recall=tuple((k, recall_at(ranks, k)) for k in cutoffs),
        reciprocal_rank=reciprocal_rank(ranks),
        ndcg=tuple((k, ndcg_at(ranks, k)) for k in cutoffs),
    )


def score_run(
    cases: Sequence[EvaluationCase],
    rankings: Mapping[str, Ranking],
    cutoffs: tuple[int, ...] = CUTOFFS,
) -> RetrievalScores:
    """Score every case of one split, then every slice."""
    _check_cutoffs(cutoffs)
    checked = _cases(cases)
    split = _one_split(checked)
    _check_pairing(checked, rankings)
    scores = {
        case.case_id: score_case(case, rankings[case.case_id], cutoffs)
        for case in checked
    }
    members = {case.case_id: _memberships(case) for case in checked}
    slices = tuple(
        _slice(
            name,
            [scores[case.case_id] for case in checked if name in members[case.case_id]],
            cutoffs,
        )
        for name in SLICES
    )
    return RetrievalScores(
        split=split,
        cutoffs=cutoffs,
        cases=tuple(scores[case.case_id] for case in checked),
        slices=slices,
    )


def _slice(name: str, scores: list[CaseScore], cutoffs: tuple[int, ...]) -> SliceScore:
    scored = [score for score in scores if score.scored]
    if not scored:
        return SliceScore(name, len(scores), 0, (), None, ())
    recall = tuple(
        (k, mean([dict(score.recall)[k] for score in scored])) for k in cutoffs
    )
    ndcg = tuple(
        (k, math.fsum(dict(score.ndcg)[k] for score in scored) / len(scored))
        for k in cutoffs
    )
    mrr = mean([cast(Fraction, score.reciprocal_rank) for score in scored])
    return SliceScore(name, len(scores), len(scored), recall, mrr, ndcg)


def _memberships(case: EvaluationCase) -> frozenset[str]:
    names = {
        "all",
        f"question:{case.question_language}",
        f"class:{case.query_class}",
        f"difficulty:{case.difficulty}",
        f"kind:{case.kind}",
    }
    # An unanswerable case has no evidence language, so no direction.
    if case.evidence_language is not None:
        names.add(f"direction:{case.direction}")
    return frozenset(names)
```

**Перевірка:** поки що не запускається: `score_case` викликає `_check_cutoffs` і `_ranking`, які додає крок 6.

## Крок 6 — Перевірити кожен вхід перед оцінюванням

**Крок із кодом.** Ви дописуєте перевірки входу — останню частину модуля.

**Простими словами.** Ці функції стежать, щоб оцінювач працював лише зі значеннями, які не можуть брехати: звичайні списки й кортежі, звичайний словник зі звичайними текстовими ключами і кейси, чиї поля досі мають типи, які дав їм завантажувач набору. Усе інше відхиляється зрозумілою типізованою помилкою, яка називає щонайбільше ID кейсу й кількість. Блок 6 показує, що йде не так без них.

| Функція | Відхиляє | Помилка |
|---|---|---|
| `_check_cutoffs` | порожнє, не кортеж, не зростає, `bool`, поза 1..1 000 | `InvalidCutoffs` |
| `_is_reference` | підклас або посилання, чиї поля не саме `str` | (використовують перевірки нижче) |
| `_check_case` | не `EvaluationCase` або поле змінено після завантаження | `InvalidCase` |
| `_cases` | не list чи tuple, або порожньо | `InvalidCase` |
| `_one_split` | кейси з обох поділів | `MixedSplits` |
| `_check_pairing` | не саме `dict` з ключами `str`, кейс двічі, кейс без ранжування, зайве ранжування | `RankingMismatch` |
| `_ranking` | не list чи tuple, понад 1 000 елементів, елемент, що не є посиланням чи `None` | `InvalidRanking` |

Зайвий ключ ранжування прийшов від того, хто викликає, і може містити що завгодно, тож повідомлення рахує зайві ключі, а не повторює їх.

Допишіть у `src/knowledge_service/evaluation_retrieval_metrics.py`, залишивши два порожні рядки після `_memberships`:

```python
def _check_cutoffs(cutoffs: tuple[int, ...]) -> None:
    if (
        type(cast(object, cutoffs)) is not tuple
        or not cutoffs
        or any(type(k) is not int or not 1 <= k <= MAX_RANKING for k in cutoffs)
        or list(cutoffs) != sorted(set(cutoffs))
    ):
        raise InvalidCutoffs(
            f"cut-offs must be increasing ints from 1 to {MAX_RANKING}"
        )


def _is_reference(item: object) -> bool:
    # Exact types only: a subclass could lie about its hash or equality.
    return (
        type(item) is EvidenceReference
        and type(item.document) is str
        and type(item.heading) is str
    )


def _check_case(case: EvaluationCase) -> None:
    # The loader checked the case, but a frozen dataclass can still be
    # changed with object.__setattr__; recheck every field scoring reads.
    if type(cast(object, case)) is not EvaluationCase:
        raise InvalidCase("every case must be an EvaluationCase")
    labels = (
        (case.split, Split),
        (case.question_language, Language),
        (case.query_class, QueryClass),
        (case.difficulty, Difficulty),
        (case.kind, CaseKind),
    )
    expected = cast(object, case.expected_evidence)
    if (
        type(cast(object, case.case_id)) is not str
        or any(type(value) is not kind for value, kind in labels)
        or case.question_language not in _LANGUAGES
        or (
            case.evidence_language is not None
            and case.evidence_language not in _LANGUAGES
        )
        or type(expected) is not tuple
        or not all(_is_reference(item) for item in case.expected_evidence)
        or len(set(case.expected_evidence)) != len(case.expected_evidence)
    ):
        raise InvalidCase("a case was changed after the dataset loaded it")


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
    cases: tuple[EvaluationCase, ...], rankings: Mapping[str, Ranking]
) -> None:
    if type(cast(object, rankings)) is not dict or any(
        type(cast(object, key)) is not str for key in rankings
    ):
        raise RankingMismatch("rankings must be a dict keyed by case ID")
    seen: set[str] = set()
    for case in cases:
        if case.case_id in seen:
            raise RankingMismatch(f"case {case.case_id} appears twice")
        seen.add(case.case_id)
        if case.case_id not in rankings:
            raise RankingMismatch(f"case {case.case_id} has no ranking")
    extra = len(rankings) - len(seen)
    if extra:
        # The keys came from the caller, so they are counted, not repeated.
        raise RankingMismatch(f"{extra} rankings name no case of this run")


def _ranking(case_id: str, ranking: Ranking) -> tuple[EvidenceReference | None, ...]:
    # A list or tuple tells the truth about its length and gives the same
    # items every time, so the bound below cannot be dodged.
    if type(cast(object, ranking)) not in (list, tuple):
        raise InvalidRanking(f"case {case_id}: a ranking must be a list or tuple")
    if len(ranking) > MAX_RANKING:
        raise InvalidRanking(
            f"case {case_id}: a ranking holds at most {MAX_RANKING} Chunks"
        )
    items = tuple(ranking)
    if any(item is not None and not _is_reference(item) for item in items):
        raise InvalidRanking(
            f"case {case_id}: a ranking holds references and Nones only"
        )
    return items
```

**Перевірка:** `uv run ruff check src/knowledge_service/evaluation_retrieval_metrics.py` і `uv run pyright src/knowledge_service/evaluation_retrieval_metrics.py` нічого не повідомляють.

## Крок 7 — Протестувати модуль

**Крок із кодом.** Ви пишете тести для нового модуля.

**Простими словами.** Тести будують маленькі кейси в коді, дають оцінювачу ранжування, які можна перевірити вручну, і порівнюють кожну оцінку з числом, порахованим на папері. Потім вони перевіряють порожні кейси й зрізи, відхилений вхід і ворожі входи з блоку 6. Два тести властивостей пробують багато випадкових ранжувань: кожна оцінка лишається між 0 і 1, а повтор поверненого фрагмента ніколи не підвищує оцінку.

| Група | Тести |
|---|---|
| один кейс | іграшкове ранжування з «Що ви зробите»; мітки за значенням; повторене посилання; `None` займає місце; порожнє ранжування дає 0; кейс без відповіді не має оцінки; стеля recall, коли k менше за кількість релевантних фрагментів |
| запуск і його зрізи | звичайні середні за оціненими кейсами (MRR 2/3); ті самі 18 зрізів у кожному запуску; порожні зрізи нічого не звітують; без напрямку для кейсу без відповіді; порядок кейсів не важить |
| відхилений вхід | обидва поділи; відсутнє, зайве чи подвоєне ранжування; порожній запуск; неправильні й задовгі ранжування; сама межа 1 000; погані пороги; не кейси; жодного заголовка в повідомленнях; `rankings`, що не є словником |
| властивості | оцінки лишаються в 0..1; повтор фрагментів нічого не змінює |
| ворожий вхід | кожна знахідка з блоку 6 |

`_case` будує коректний `EvaluationCase`: з відповіддю, коли передаєте посилання, і без відповіді, коли не передаєте жодного. `_changed` через `object.__setattr__` робить те, що з замороженим кейсом може зробити лише ворожий виклик. `PRIVATE_HEADING` — маркер: тест не проходить, якщо він колись з'явиться в повідомленні про помилку.

Створіть `tests/test_evaluation_retrieval_metrics.py`:

```python
"""Retrieval scores of a released dataset: labels, empty cases, and slices."""

import dataclasses
import math
from fractions import Fraction
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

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
from knowledge_service.evaluation_retrieval_metrics import (
    CUTOFFS,
    MAX_RANKING,
    SLICES,
    InvalidCase,
    InvalidCutoffs,
    InvalidRanking,
    MixedSplits,
    RankingMismatch,
    RetrievalScoringError,
    relevant_ranks,
    score_case,
    score_run,
)
from knowledge_service.language import Language

A = EvidenceReference("public/leave.md", "Leave > Days")
B = EvidenceReference("public/leave.md", "Leave > Carry over")
X = EvidenceReference("public/travel.md", "Travel > Hotels")
Y = EvidenceReference("public/travel.md", "Travel > Trains")
PRIVATE_HEADING = "Секретний розділ"
# 1 / log2(rank + 1) for ranks 1 to 4, written out by hand.
W1, W2, W3, W4 = 1.0, 1 / math.log2(3), 0.5, 1 / math.log2(5)


def _case(case_id: str, *expected: EvidenceReference, **changes: Any) -> EvaluationCase:
    answerable = bool(expected)
    case = EvaluationCase(
        case_id=case_id,
        split=Split.TEST,
        family=f"{case_id}-family",
        question="How many days of leave?",
        question_language=Language.ENGLISH,
        evidence_language=Language.ENGLISH if answerable else None,
        query_class=QueryClass.PLAIN,
        difficulty=Difficulty.EASY,
        kind=CaseKind.STANDARD,
        answerability=(
            Answerability.ANSWERABLE if answerable else Answerability.UNANSWERABLE
        ),
        reader=Reader("eval-reader"),
        expected_evidence=expected,
        forbidden_evidence=(),
        hostile_evidence=(),
        claims=(Claim("Twenty-four days.", (0,)),) if answerable else (),
        origin=CaseOrigin(OriginMethod.WRITTEN),
        reviewer="reviewer-a",
    )
    return dataclasses.replace(case, **changes)


def _slice(scores: Any, name: str) -> Any:
    return next(item for item in scores.slices if item.name == name)


# --- one case ---------------------------------------------------------------


def test_a_toy_ranking_gives_the_hand_calculated_scores() -> None:
    # Relevant: A and B. Returned: X, A, Y, B -> ranks 2 and 4.
    score = score_case(_case("toy", A, B), [X, A, Y, B])

    assert score.ranks == (2, 4)
    assert score.recall == (
        (1, Fraction(0)),
        (3, Fraction(1, 2)),
        (5, Fraction(1)),
        (10, Fraction(1)),
    )
    assert score.reciprocal_rank == Fraction(1, 2)
    ndcg = dict(score.ndcg)
    assert ndcg[1] == 0.0
    assert math.isclose(ndcg[3], W2 / (W1 + W2), rel_tol=1e-12)
    assert math.isclose(ndcg[5], (W2 + W4) / (W1 + W2), rel_tol=1e-12)
    assert round(ndcg[3], 4) == 0.3869
    assert round(ndcg[5], 4) == 0.6509


def test_labels_match_by_path_and_heading_not_by_object() -> None:
    # A fresh reference equal to A, as a new ingestion would produce.
    again = EvidenceReference("public/leave.md", "Leave > Days")

    assert score_case(_case("same", A), [again]).ranks == (1,)


def test_a_repeated_reference_counts_at_its_first_position_only() -> None:
    score = score_case(_case("twice", A, B), [A, A, B])

    assert score.ranks == (1, 3)
    assert dict(score.recall)[1] == Fraction(1, 2)
    assert math.isclose(dict(score.ndcg)[3], (W1 + W3) / (W1 + W2), rel_tol=1e-12)


def test_an_unnamed_chunk_still_takes_a_place() -> None:
    assert score_case(_case("gap", A), [None, None, A]).ranks == (3,)


def test_an_empty_ranking_scores_zero_everywhere() -> None:
    score = score_case(_case("missed", A), [])

    assert score.scored
    assert score.ranks == (None,)
    assert all(value == 0 for _, value in score.recall)
    assert score.reciprocal_rank == 0
    assert all(value == 0.0 for _, value in score.ndcg)


def test_an_unanswerable_case_has_no_score() -> None:
    score = score_case(_case("no-answer"), [A, B])

    assert not score.scored
    assert score.ranks == ()
    assert score.recall == ()
    assert score.reciprocal_rank is None
    assert score.ndcg == ()


def test_more_relevant_chunks_than_k_cap_recall_but_not_ndcg() -> None:
    score = score_case(_case("wide", A, B), [A, B], cutoffs=(1,))

    assert score.recall == ((1, Fraction(1, 2)),)
    assert score.ndcg == ((1, 1.0),)


# --- a run and its slices ---------------------------------------------------


def test_slices_are_plain_means_over_scored_cases() -> None:
    cases = [
        _case("first", A),
        _case("second", A, question_language=Language.UKRAINIAN),
        _case("third"),
    ]
    rankings = {"first": [A], "second": [X, Y, A], "third": [X]}

    scores = score_run(cases, rankings, cutoffs=(1, 3))

    everything = _slice(scores, "all")
    assert (everything.cases, everything.scored) == (3, 2)
    assert everything.recall == ((1, Fraction(1, 2)), (3, Fraction(1)))
    assert everything.mrr == Fraction(2, 3)
    assert math.isclose(dict(everything.ndcg)[3], (1 + W3) / 2, rel_tol=1e-12)
    ukrainian = _slice(scores, "question:uk")
    assert (ukrainian.cases, ukrainian.scored, ukrainian.mrr) == (1, 1, Fraction(1, 3))
    assert _slice(scores, "direction:uk->en").mrr == Fraction(1, 3)
    assert scores.split is Split.TEST
    assert [score.case_id for score in scores.cases] == ["first", "second", "third"]


def test_every_run_reports_the_same_slices_in_the_same_order() -> None:
    scores = score_run([_case("only", A)], {"only": [A]})

    assert tuple(item.name for item in scores.slices) == SLICES
    assert scores.cutoffs == CUTOFFS


def test_a_slice_without_scored_cases_has_no_scores_not_zero() -> None:
    scores = score_run([_case("only")], {"only": []})

    for item in scores.slices:
        assert item.scored == 0
        assert item.recall == ()
        assert item.mrr is None
        assert item.ndcg == ()
    assert _slice(scores, "all").cases == 1
    assert _slice(scores, "kind:injection").cases == 0


def test_an_unanswerable_case_joins_no_direction_slice() -> None:
    scores = score_run([_case("only")], {"only": []})

    directions = [item for item in scores.slices if item.name.startswith("direction")]
    assert all(item.cases == 0 for item in directions)
    assert _slice(scores, "question:en").cases == 1


def test_the_order_of_cases_does_not_change_a_slice() -> None:
    cases = [_case(f"case-{n}", A, B) for n in range(7)]
    rankings = {case.case_id: [X] * n + [A, Y, B] for n, case in enumerate(cases)}

    forward = score_run(cases, rankings)
    backward = score_run(cases[::-1], rankings)

    assert forward.slices == backward.slices


# --- refused input ----------------------------------------------------------


def test_cases_from_both_splits_are_refused() -> None:
    cases = [_case("dev-case", A, split=Split.DEV), _case("test-case", A)]

    with pytest.raises(MixedSplits):
        score_run(cases, {"dev-case": [A], "test-case": [A]})


def test_a_case_without_a_ranking_is_refused() -> None:
    with pytest.raises(RankingMismatch, match="case lonely has no ranking"):
        score_run([_case("lonely", A)], {})


def test_a_ranking_for_an_unknown_case_is_refused_without_repeating_it() -> None:
    with pytest.raises(RankingMismatch) as caught:
        score_run([_case("known", A)], {"known": [A], PRIVATE_HEADING: [A]})

    assert PRIVATE_HEADING not in str(caught.value)


def test_a_case_listed_twice_is_refused() -> None:
    case = _case("twice", A)

    with pytest.raises(RankingMismatch, match="appears twice"):
        score_run([case, case], {"twice": [A]})


def test_an_empty_run_is_refused() -> None:
    with pytest.raises(InvalidCase):
        score_run([], {})


@pytest.mark.parametrize("ranking", ["ab", b"ab", None, 5, [A, "public/leave.md"]])
def test_a_malformed_ranking_is_refused(ranking: object) -> None:
    with pytest.raises(InvalidRanking):
        score_case(_case("bad", A), ranking)  # pyright: ignore[reportArgumentType]


def test_an_overlong_ranking_is_refused() -> None:
    with pytest.raises(InvalidRanking):
        score_case(_case("long", A), [None] * (MAX_RANKING + 1))


def test_a_ranking_at_the_limit_is_scored() -> None:
    score = score_case(_case("limit", A), [None] * (MAX_RANKING - 1) + [A])

    assert score.ranks == (MAX_RANKING,)


@pytest.mark.parametrize(
    "cutoffs",
    [(), (0,), (3, 1), (1, 1), (True,), (1.0,), [1, 3], (MAX_RANKING + 1,), None],
)
def test_bad_cutoffs_are_refused(cutoffs: object) -> None:
    with pytest.raises(InvalidCutoffs):
        score_case(_case("cut", A), [A], cutoffs)  # pyright: ignore[reportArgumentType]


@pytest.mark.parametrize("cases", ["abc", None, [object()], iter([])])
def test_cases_that_are_not_evaluation_cases_are_refused(cases: object) -> None:
    with pytest.raises(InvalidCase):
        score_run(cases, {})  # pyright: ignore[reportArgumentType]


def test_errors_never_repeat_a_heading() -> None:
    secret = EvidenceReference("public/leave.md", PRIVATE_HEADING)
    with pytest.raises(RetrievalScoringError) as caught:
        score_case(_case("quiet", secret), [secret, PRIVATE_HEADING])  # pyright: ignore[reportArgumentType]

    assert PRIVATE_HEADING not in str(caught.value)


# --- properties -------------------------------------------------------------

POOL = (A, B, X, Y)
rankings = st.lists(st.one_of(st.none(), st.sampled_from(POOL)), max_size=12)
expected_sets = st.lists(st.sampled_from(POOL), min_size=1, max_size=4, unique=True)


@given(expected=expected_sets, ranking=rankings)
def test_scores_stay_between_zero_and_one(
    expected: list[EvidenceReference], ranking: list[EvidenceReference | None]
) -> None:
    score = score_case(_case("any", *expected), ranking)

    assert all(0 <= value <= 1 for _, value in score.recall)
    assert score.reciprocal_rank is not None
    assert 0 <= score.reciprocal_rank <= 1
    assert all(0.0 <= value <= 1.0 for _, value in score.ndcg)


@given(expected=expected_sets, ranking=rankings)
def test_repeating_a_returned_chunk_never_raises_a_score(
    expected: list[EvidenceReference], ranking: list[EvidenceReference | None]
) -> None:
    # Appending copies of what was already returned finds nothing new.
    case = _case("any", *expected)

    before = score_case(case, ranking)
    after = score_case(case, ranking + [item for item in ranking if item])

    assert after == before


@pytest.mark.parametrize("rankings", [None, [("only", [A])], "only"])
def test_rankings_that_are_not_a_mapping_are_refused(rankings: object) -> None:
    with pytest.raises(RankingMismatch):
        score_run([_case("only", A)], rankings)  # pyright: ignore[reportArgumentType]


# --- hostile input found by the adversarial review ---------------------------


def _changed(case: EvaluationCase, field: str, value: object) -> EvaluationCase:
    # What only object.__setattr__ can do to a frozen, loaded case.
    object.__setattr__(case, field, value)
    return case


def test_relevant_ranks_checks_the_case_too() -> None:
    with pytest.raises(InvalidCase):
        relevant_ranks(None, [])  # pyright: ignore[reportArgumentType]


def test_a_huge_range_is_refused_before_its_length_is_read() -> None:
    with pytest.raises(InvalidRanking):
        score_case(_case("huge", A), range(10**20))  # pyright: ignore[reportArgumentType]


class _LyingList(list[EvidenceReference | None]):
    def __len__(self) -> int:
        return 1


def test_a_list_subclass_cannot_lie_about_its_length() -> None:
    with pytest.raises(InvalidRanking):
        score_case(_case("lying", A), _LyingList([None] * 5 + [A]))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("expected_evidence", (A, A)),
        ("expected_evidence", None),
        ("expected_evidence", [A]),
        ("split", "prod"),
        ("case_id", ["not", "a", "string"]),
        ("kind", "standard"),
        ("question_language", Language.MIXED),
        ("evidence_language", Language.UNKNOWN),
    ],
)
def test_a_case_changed_after_loading_is_refused(field: str, value: object) -> None:
    case = _changed(_case("changed", A), field, value)

    with pytest.raises(InvalidCase):
        score_case(case, [A])
    with pytest.raises(InvalidCase):
        score_run([case], {"changed": [A]})


class _Exploding:
    def __hash__(self) -> int:
        raise RuntimeError(PRIVATE_HEADING)


def test_a_changed_reference_is_refused_without_hashing_it() -> None:
    hostile = EvidenceReference("public/leave.md", "Leave > Days")
    object.__setattr__(hostile, "heading", _Exploding())

    with pytest.raises(InvalidRanking) as caught:
        score_case(_case("hostile", A), [hostile])

    assert PRIVATE_HEADING not in str(caught.value)


class _AlwaysEqual(str):
    __hash__ = str.__hash__

    def __eq__(self, other: object) -> bool:
        return True


@pytest.mark.parametrize(
    "rankings",
    [
        {_AlwaysEqual("only"): [A]},
        {"only": [A], 7: [B]},
    ],
)
def test_rankings_with_odd_keys_are_refused(rankings: object) -> None:
    with pytest.raises(RankingMismatch):
        score_run([_case("only", A)], rankings)  # pyright: ignore[reportArgumentType]
```

**Перевірка:** `uv run pytest tests/test_evaluation_retrieval_metrics.py -q` друкує `57 passed`.

## Крок 8 — Задокументувати метрики

**У цьому кроці коду немає.** Ви додаєте один розділ до стратегії оцінювання, щоб наступні уроки знали, що означають числа.

У `docs/evaluation.md` знайдіть абзац під таблицею Metrics, що починається з «Establish thresholds only after measuring a named baseline.» Під ним, над `## Judge policy`, додайте:

```markdown
### Retrieval metrics

`knowledge_service.evaluation_retrieval_metrics` scores the rankings of one run over one split of a released dataset. The caller hands over, per case ID, the Chunks its search returned in order, each named by Document path and heading path, or None for a Chunk no reference can name. `score_run` returns every case's scores and the same 18 slices on every run: all cases, each question language, each direction, each query class, each difficulty, and each kind.

- A Chunk is relevant when the case's expected evidence names it. Labels are matched by path and heading, never by Chunk ID, so they survive re-ingestion. Every relevant Chunk has gain 1: the dataset holds no grades.
- Recall@k and the reciprocal rank are exact fractions (`retrieval.ranking_metrics`). nDCG@k weighs a Chunk at rank r by 1 / log2(r + 1) and divides by the best order of the case's relevant Chunks within k. With more relevant Chunks than k, Recall@k cannot reach 1, while nDCG@k can.
- A reference returned twice counts at its first position; a None still takes a position.
- An unanswerable case has no retrieval score; it is counted in its slices and left out of their means. A slice with no scored case reports no score, never 0. An answerable case with an empty ranking scores 0.
- A slice is the plain mean over its scored cases; it reports how many cases it holds and how many were scored.
- A run is one split (`MixedSplits`), and every case has exactly one ranking (`RankingMismatch`). Cases and rankings are plain lists or tuples, and each case is checked again before scoring (`InvalidCase`). Rankings hold at most 1,000 Chunks; cut-offs are increasing ints from 1 to 1,000. Errors name case IDs and counts, never text.

Forbidden and hostile evidence do not change these scores; leakage is the security metric's job.
```

**Перевірка:** `make docs-check` проходить.

## Крок 9 — Запустити перевірки, навмисно зламати код, записати докази

**У цьому кроці коду немає** (крім тимчасових поломок, які ви скасовуєте). Ви доводите, що перевірки проходять і що кожне правило має тест, який помічає його поломку.

Запустіть вузьку перевірку, потім усі перевірки:

```bash
uv run pytest tests/test_ranking_metrics.py tests/test_evaluation_retrieval_metrics.py -q
make format-check
make lint
make typecheck
make test-unit
make docs-check
git diff --check
git add -N src/knowledge_service/evaluation_retrieval_metrics.py tests/test_evaluation_retrieval_metrics.py
pre-commit run --files src/knowledge_service/retrieval/ranking_metrics.py src/knowledge_service/evaluation_retrieval_metrics.py tests/test_ranking_metrics.py tests/test_evaluation_retrieval_metrics.py docs/evaluation.md
```

Очікувано: 62 і 57 passed у вузькій перевірці; близько 4 600 модульних тестів пройшли в `make test-unit` (у моєму запуску: 4600 passed, 4 skipped). Інтеграційні тести не потрібні: тут ніщо не торкається PostgreSQL чи Redis.

Потім зробіть кожну поломку нижче, запустіть обидва файли тестів, побачте, що названий тест не проходить, і скасуйте поломку. Запускайте pytest з `PYTHONDONTWRITEBYTECODE=1`, щоб Python не взяв застарілий скомпільований файл.

| Поломка | Тест, який має не пройти |
|---|---|
| `ranking_metrics.py`: `if len(set(found)) != len(found):` → `if False:` | `test_a_bad_rank_list_is_refused_by_ndcg` (два випадки) |
| `ranking_metrics.py`: `range(1, min(k, len(ranks)) + 1)` → `range(1, k + 1)` | 12 тестів, серед них `test_a_toy_ranking_gives_the_hand_calculated_scores` |
| `first.setdefault(reference, position)` → `first[reference] = position` | `test_a_repeated_reference_counts_at_its_first_position_only` |
| у `_slice` повертати оцінки `Fraction(0)` і `0.0` замість порожніх, коли нічого не оцінено | `test_a_slice_without_scored_cases_has_no_scores_not_zero` |
| у `_one_split` `if len(splits) != 1:` → `if False:` | `test_cases_from_both_splits_are_refused` |
| у `_check_pairing` `if extra:` → `if False:` | `test_a_ranking_for_an_unknown_case_is_refused_without_repeating_it` |
| у `_ranking` `if len(ranking) > MAX_RANKING:` → `if False:` | `test_an_overlong_ranking_is_refused` |
| у `_check_case` видалити рядок `or len(set(case.expected_evidence)) != len(case.expected_evidence)` | `test_a_case_changed_after_loading_is_refused[expected_evidence-value0]` |
| у `_ranking` `if type(cast(object, ranking)) not in (list, tuple):` → `if isinstance(ranking, (str, bytes)):` | `test_a_huge_range_is_refused_before_its_length_is_read` і ще три |

Кожен рядок перевірено під час підготовки уроку.

Напишіть файл доказів `docs/evidence/M10-T06-implement-retrieval-metrics.md`: інваріант, очікувана відмова й відповідальні з кроку 1; ваш прогноз і як він порівнявся; що змінилося (файли й публічні імена); порахована вручну іграшкова таблиця з «Що ви зробите»; кількості тестів; поломки; перевірки; відомі обмеження:

- кожен релевантний фрагмент має gain 1, бо набір не записує градацій;
- Recall@k не може досягти 1, коли в кейсу більше релевантних фрагментів, ніж k;
- заборонені й ворожі докази не змінюють цих оцінок; витоки рахують наступні уроки;
- оцінювач поки ніхто не викликає; це зробить раннер з M10-T11, і лише тоді можна буде оцінити випущений набір;
- при 3 випущених кейсах більшість зрізів порожні, а непорожні тримаються на одному-двох кейсах.

Жодного зовнішнього виклику не було, нічого не витрачено.

## Чекліст завершення

- [ ] `ndcg_at` є в `src/knowledge_service/retrieval/ranking_metrics.py`, а `tests/test_ranking_metrics.py` проходить: 62 passed.
- [ ] `src/knowledge_service/evaluation_retrieval_metrics.py` існує; ruff і pyright нічого не повідомляють.
- [ ] `tests/test_evaluation_retrieval_metrics.py` проходить: 57 passed.
- [ ] Іграшкове ранжування X, A, Y, B дає оцінки з таблиці на початку, і ви можете порахувати їх на папері.
- [ ] `docs/evaluation.md` має розділ «Retrieval metrics», і `make docs-check` проходить.
- [ ] Кожну навмисну поломку спіймав її тест.
- [ ] Усі перевірки проходять: формат, лінтер, типи, модульні тести, документація, хуки.
- [ ] Файл доказів записує інваріант, відповідальних, кількості, поломки й відомі обмеження.

Коли закінчите, поділіться своєю реалізацією чи будь-якою помилкою, і я перегляну.

## Питання для роздумів

1. Ваш оцінювач показує MRR 0.80 для запуску. Через тиждень у раннері з'являється баг, і він передає кожне ранжування задом наперед, найкращий фрагмент останнім. Яка з оцінок Recall@10, MRR і nDCG@10 це помітить, а яка може не змінитися зовсім?
2. Ви знову імпортуєте корпус, і тепер розбиття ділить один довгий розділ на два фрагменти з однаковим шляхом заголовків. Пошук повертає обидва, на місцях 1 і 2. Що кажуть оцінки для кейсу, який очікує цей заголовок, і чому це чесна відповідь?
3. Колега каже: «Кейси без відповіді мають отримувати 1, коли пошук нічого не повертає, бо це правильна поведінка». Що це зробить з MRR, коли наступна версія набору додасть двадцять кейсів без відповіді, і де натомість треба міряти «нічого не повертає, коли ніщо не відповідає»?
4. Після зміни загальний MRR зростає з 0.80 до 0.82, а `direction:uk->en` падає з 0.60 до 0.45. У цьому зрізі 4 оцінені кейси. Який висновок ви робите і що хотіли б знати, перш ніж довіряти будь-якому з цих чисел?
5. Ранжування кейсу з дозволами містить фрагмент, який його читач не має бачити, на місці 1. Що кажуть ці оцінки і яка пізніша частина проєкту має це спіймати?
6. Що показало б, що цей дизайн хибний? Наприклад: який висновок ви зробили б, якби nDCG@10 зростала від релізу до релізу, а користувачі не знаходили відповіді швидше, або якби більшість кейсів мала більше релевантних фрагментів, ніж 10?
