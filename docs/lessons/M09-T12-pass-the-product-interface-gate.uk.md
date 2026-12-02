# M09-T12 — Пройти ворота розуміння продуктових інтерфейсів

Англійська версія: [M09-T12-pass-the-product-interface-gate.md](M09-T12-pass-the-product-interface-gate.md)

Завдання: [M09-T12 — Pass the product-interface understanding gate](../curriculum/milestones/M09-product-interfaces/M09-T12-pass-the-product-interface-gate.md)

## Що ви зробите

Цей урок закриває етап M09. Сервіс відповідає на Питання (Question) через два входи: власний API і вхід у стилі OpenAI, яким користується Open WebUI. Ви доведете, що обидва входи ведуть до того самого коду відповідей. Ви перемалюєте, як працює вхід OpenAI, навмисно зламаєте потік і за журналами з'ясуєте, чому він зламався. Потім ви додасте одне нове поле до нативного API, не змінивши жодного байта, який отримує клієнт OpenAI.

Конкретний приклад. Аліса двічі питає «How long does a VPN session last?»: один раз зі скрипта, що викликає нативний API, другий раз з Open WebUI. Обидва запити несуть її токен.

| Момент | Нативний клієнт (`POST /v1/questions`) | Клієнт OpenAI (`POST /openai/v1/chat/completions`) | Усередині сервісу |
|---|---|---|---|
| запит надходить | надсилає `{"text": "..."}` | надсилає `model`, `messages`, `stream: true` | перевіряє токен, роль, ліміт запитів, потім читає тіло |
| будується Питання | тіло і є Питанням | найновіше повідомлення користувача стає Питанням | в обох випадках той самий об'єкт `Question` |
| готується відповідь | | | `AnswerStreamer.open` виконується один раз: пошук, перевірки, модель |
| перша подія | `metadata` з `"language":"en"`, нове поле | фрагмент, що називає роль `assistant` | пишеться нативна подія `metadata` |
| надходить текст | події `text_delta`, шматок за шматком | поки нічого: адаптер притримує текст | модель передає потік |
| рішення | `citation`, `usage`, `completion` | один фрагмент з усім текстом і списком «Sources», потім `[DONE]` | політика вирішує відповісти |

Нативний клієнт бачить нове поле `language`. Клієнт OpenAI отримує ті самі байти, що й до цього уроку.

| Що вимагає завдання | Де це зроблено |
|---|---|
| Пояснити нативний і сумісний інтерфейси | Блоки 1 і 2; Крок 2 |
| Перемалювати потік адаптера | Крок 3 |
| Діагностувати зламаний потік | Блоки 3 і 6; Кроки 5 і 8 |
| Додати одне нативне поле, не зламавши сумісності | Блоки 4 і 5; Кроки 4, 6 і 7 |
| Докази того, що обидва транспорти й далі викликають один робочий процес застосунку | Крок 6 (`test_every_transport_opens_the_one_workflow_once`) |
| Випадки успіху, межі та типізованої помилки чи відмови; справжня інфраструктура там, де це важливо | Крок 6 (модульні тести), Крок 10 (інтеграційний набір на PostgreSQL), Крок 9 (необов'язковий живий запуск) |
| Явна поведінка при повторі та скасуванні | Блок 7 |
| Пояснити, що спростувало б дизайн | Крок 8 і питання для роздумів |
| Оновити лише зачеплену документацію | Кроки 3 і 7 |

Цей урок містить код: Кроки 4, 5, 6 і 7 змінюють код і тести. Кроки 1, 2, 3, 8, 9 і 10 коду не потребують, хоча Крок 3 редагує документ, а Крок 8 робить тимчасову поломку в один рядок, яку ви потім скасовуєте.

Терміни цього уроку:

- **Нативний інтерфейс (native interface):** власний API сервісу під `/v1`. Його форми відповідають ідеям сервісу: Питання, Докази (Evidence), Цитування (Citation), відмова від відповіді (abstention).
- **Сумісний інтерфейс, або адаптер (adapter):** маршрути під `/openai/v1`. Вони говорять протоколом Chat Completions від OpenAI, тож інструменти, створені для OpenAI, працюють без змін. Адаптер лише перекладає; він нічого не вирішує.
- **Транспорт (transport):** протокол, яким надходить запит. Тут їх два: нативний SSE і протокол OpenAI.
- **Робочий процес (workflow):** код, що виконує роботу. Тут це `AnswerStreamer`: пошук, перевірки, модель, рішення.
- **SSE (Server-Sent Events):** одна HTTP-відповідь, яка лишається відкритою і надсилає текстові події одну за одною.
- **Суворий читач (strict reader):** `AnswerEventReader`, який приймає подію лише в тих самих байтах, які надіслав би записувач. Один зайвий пробіл чи один незнайомий ключ, і він відкидає весь потік.
- **Додавальна зміна (additive change):** зміна, що лише додає, наприклад нове поле. Клієнт, який ігнорує незнайоме, працює далі.
- **Мінорна версія (minor version):** середнє число в `1.1.0`. Воно зростає при додавальній зміні. Перше число зростає лише при зміні, що ламає робочого клієнта.

## Перш ніж почати

Цей розділ пояснює кожен вибір, від якого залежить код уроку. Прочитайте його першим; кроки спираються на нього.

### 1. Два входи, одна кімната

У сервісу один робочий процес відповідей, `AnswerStreamer`. Обидва маршрути викликають його метод `open` з тими самими трьома речами: Питанням, читачем (хто питає) і ідентифікатором запиту.

```python
# POST /v1/questions, in src/knowledge_service/app.py
streamer.open(question, reader=caller.reader, request_id=request_id)

# POST /openai/v1/chat/completions, the same file
answering.open(question, reader=caller.reader, request_id=request_id)
```

Різниться лише форма того, що входить і що виходить:

| | Нативний інтерфейс | Адаптер, сумісний з OpenAI |
|---|---|---|
| Запит | `{"text": "..."}` | `model`, `messages` і кілька опцій; усе інше відкидається з назвою |
| Хто вирішує, що відповісти | `AnswerStreamer` | той самий `AnswerStreamer` |
| Цитування | по одній події `citation`, як дані | список «Sources» у Markdown наприкінці тексту |
| Відмова від відповіді | `completion` з `abstain` і фіксованим повідомленням | фіксоване повідомлення як текст відповіді |
| Помилка після заголовків | подія `error` | `data: {"error": ...}` і без `[DONE]` |
| Коли приходить текст | як модель його пише | увесь одразу, після рішення |

Прихований базовий факт: адаптер є **клієнтом** нативного потоку. Він сам не звертається до моделі. Він відкриває нативний потік, читає його через `AnswerEventReader`, той самий суворий читач, яким тести користуються як нативним клієнтом, і лише потім пише фрагменти OpenAI. Тож кожне правило нативного потоку адаптер успадковує, а будь-яка зміна нативного потоку доходить до адаптера через цього читача.

Чому це важливо: авторизація, пошук, політика відмов, перевірка Цитувань і журнал аудиту живуть в одному місці. Другий вхід, який звертався б до моделі напряму, потребував би власної копії кожного з них, і копії розійшлися б. ADR 0004 фіксує цей вибір.

Побутова аналогія: ресторан із залою і віконцем доставки. Обидва передають замовлення на ту саму кухню. Віконце доставки перекладає їжу в коробки; воно ніколи не готує.

### 2. Чому адаптер притримує текст

Нативний клієнт може забрати текст назад. Коли потік закінчується відмовою, він викидає надісланий текст і показує замість нього фіксоване повідомлення. Клієнт OpenAI так не може: кожен отриманий фрагмент додається на екран.

| Момент | Нативний потік | Що показує нативний клієнт | Що надсилає адаптер |
|---|---|---|---|
| модель пише «You get 99 days» | `text_delta` «You get 99 days» | «You get 99 days» | лише фрагмент із роллю |
| політика бачить, що це не підтверджено | `completion` з `abstain` | замінює текст фіксованим повідомленням | один фрагмент із фіксованим повідомленням, потім `[DONE]` |

Якби адаптер передавав текст одразу, Open WebUI показав би непідтверджене твердження, а після нього відмову. Тому адаптер чекає на рішення. Ціна — час: клієнт OpenAI бачить перші слова пізніше, ніж нативний клієнт.

### 3. Зламаний потік: що бачить кожна сторона

«Зламаний» означає, що потік порушує власні правила: подія, яку читач відкидає, або потік, що зупиняється без `completion` чи `error`. Припустімо, перша подія нативного потоку має значення, якого читач не приймає, наприклад `"language":"mixed"`.

| Момент | Нативний потік | Адаптер | Клієнт OpenAI |
|---|---|---|---|
| перша подія | `metadata` з `"language":"mixed"` | читач кидає `InvalidEventStream` | |
| | | пише в журнал `native answer stream unusable: InvalidEventStream` | |
| | | пише одну подію помилки | `data: {"error": {"code": "internal_error", ...}}`, без фрагмента з роллю, без `[DONE]` |
| кінець | | пише в журнал `chat stream ended` з `outcome: failed` | бібліотека клієнта кидає помилку |

Прихований базовий факт: щойно заголовки надіслано, статус уже 200 і змінитися не може. Тож єдиний чесний спосіб сказати «це не вдалося» — остання подія у формі помилки самого протоколу. Потік без `[DONE]` для клієнта OpenAI ніколи не завершений, тож він не сплутає половину відповіді з цілою.

Два рядки журналу підказують, де зламалося. «answer stream ended» — запис нативної сторони. «chat stream ended» — запис адаптера. Якщо нативна сторона каже `completed`, а адаптер каже `failed`, то нативний потік був правильним за власними правилами, а адаптер не зміг його прочитати. Така картина вказує на читача, а не на модель чи базу даних. Крок 6 має тест саме на цей випадок. У цьому коді записувач і читач ділять одну книгу правил, тож поломка в Кроці 8 натомість валить обидві сторони; Блок 6 пояснює, як це виглядало.

### 4. Нове поле: яку мову обрав сервер

Сервер уже обирає мову для кожного Питання: українську, коли в Питанні більше кириличних літер, ніж латинських, інакше англійську. Цей вибір він використовує для повідомлення про відмову. Адаптер за тим самим правилом пише «Sources» або «Джерела». Нативний клієнт не мав способу дізнатися цей вибір; він міг лише вгадувати.

Нове поле кладе вибір у першу подію:

```text
before: data: {"version":"2","request_id":"3f2a9c4e-1b7d-4e8a-9f60-2c5d8e1a7b34"}
after:  data: {"version":"2","request_id":"3f2a9c4e-1b7d-4e8a-9f60-2c5d8e1a7b34","language":"en"}
```

Це `en` або `uk`, ніколи `mixed` чи `unknown`, бо правило обирає лише ці дві. Поле називає мову повідомлення про відмову. Повідомлення про помилки мають лише одну мову, тож про них поле нічого не каже.

| Де | Що відбувається |
|---|---|
| `AnswerStreamer.open` | обирає мову і будує з нею подію `metadata` |
| `AnswerEventWriter.metadata` | відкидає все, крім англійської чи української |
| `AnswerEventReader` | приймає поле, коли воно є, і зберігає його в `StreamedAnswer.language` |
| адаптер OpenAI | читає його через читача і нічого з нього не пише |
| `docs/api/README.md` | документує його разом із новим правилом для клієнтів |

### 5. Чому версія лишається `2`, а мінорне число зростає

Додати поле можна було двома способами.

| Вибір | Що робить клієнт, який перевіряє версію | Що робить клієнт, який ігнорує незнайомі ключі |
|---|---|---|
| Нова версія потоку `3` | зупиняється на першій події: ламається кожен нинішній клієнт | теж зупиняється, бо посібник велить зупинятися на незнайомій версії |
| Лишити версію `2`, додати необов'язковий ключ | читає далі | читає далі й може використати поле |

Посібник з M09-T11 каже, що клієнт мусить зупинитися на версії, якої не знає. Тож версія `3` зупинила б усіх клієнтів одразу. Той самий посібник каже, що додане поле піднімає мінорне число, з `1.0.0` до `1.1.0`. Ми дотримуємося цього правила: потік лишається версії `2`, а контракт переходить на `1.1.0`.

Прихований базовий факт: власний читач проєкту суворий. До цього уроку він відкидав будь-який незнайомий ключ, тож старий читач відкидає новий потік. Це безпечно тут лише тому, що читач і записувач живуть в одному коді й виходять в одному релізі. Сторонній клієнт, написаний так само суворо, зламався б, і посібник тепер прямо про це каже. Це чесна ціна вибору: «додавальна» зміна є додавальною лише для клієнтів, які ігнорують незнайоме. Крок 7 додає це правило до посібника.

Як читач лишається суворим і водночас приймає обидва написання: поле необов'язкове, і коли воно порожнє, записувач пропускає ключ замість того, щоб писати `"language":null`.

```python
# before, in MetadataData
version: Literal["1", "2"]
request_id: str
```

```python
# after
version: Literal["1", "2"]
request_id: str
# Left out when None, so a stream without it keeps its old spelling.
language: Literal["en", "uk"] | None = Field(
    default=None, exclude_if=lambda value: value is None
)
```

| Байти в мережі | До | Після |
|---|---|---|
| `{"version":"2","request_id":"…"}` | приймається | приймається, `language` дорівнює None |
| `{"version":"2","request_id":"…","language":"en"}` | відкидається | приймається |
| `{"version":"2","request_id":"…","language":null}` | відкидається | відкидається: записувач ніколи так не пише |
| `{"version":"1","request_id":"…","language":"en"}` | відкидається | відкидається: жоден сервер версії 1 цього не надсилав |

Читач перевіряє значення так: записує його назад і порівнює байти. Без `exclude_if` читання старого написання записувало б його назад з доданим `"language":null`. Байти різнилися б, і кожен старий потік відкидався б.

Побутова аналогія: у бланку з'являється нове необов'язкове поле «бажана мова». Старі бланки без нього лишаються дійсними. Клерку, який відкидає будь-який бланк із незнайомим полем, треба розповісти про нього ще до того, як прийдуть нові бланки.

### 6. Знахідка рецензії: сервер відкинув власну першу подію і назвав це «cancelled»

Записувач і читач ділять один набір правил. Готуючи цей урок, ми навмисно зламали правило читача для нового поля в копії коду. Оскільки правила спільні, власний записувач сервера після цього відкинув свою першу подію.

| Момент | Що зробив сервер | Що сказав журнал |
|---|---|---|
| `open` повертається | потік готовий; жодної події ще не збудовано | «answer stream started» |
| заголовки надіслано, запитано першу подію | `writer.metadata(...)` кидає `InvalidEventStream` | |
| помилка виходить за межі потоку | з'єднання обривається | «answer stream ended» з `outcome: cancelled`, `failure: None` |

Прихований базовий факт: першу подію будували всередині потоку, після заголовків. Подія `error` не може йти першою, бо кожен потік мусить починатися з `metadata`. Тож не було способу повідомити про помилку у формі протоколу, і запис удав, що клієнт пішов.

Наскільки це погано сьогодні: мало. Сервер завжди передає лише англійську чи українську, тож на практиці записувач ніколи не відмовляє. Але хибний запис — саме те, що збиває з пантелику того, хто діагностує зламаний потік, і будь-яка наступна зміна першої події натрапила б на це.

Виправлення: будувати першу подію в `open`, до будь-яких заголовків, де помилки вже є звичайними HTTP-помилками.

```python
# before: in _events, after the headers
writer = AnswerEventWriter(plan.request_id)
...
yield writer.metadata()
```

```python
# after: in open, before the headers
language = question_language(question.text)
writer = AnswerEventWriter(request_id)
first = writer.metadata(language=language)
...
# and in _events
yield first
```

| | До | Після |
|---|---|---|
| Відкинута перша подія | обрив з'єднання після 200 | HTTP 500 `internal_error`, у нативній формі помилки або у формі OpenAI |
| Запис | `cancelled`, без причини | `failed`, `InvalidEventStream` |
| Усе після першої події | без змін | без змін |

### 7. Повтор, скасування і зміна авторизації

- **Повтор:** потік не можна продовжити. Клієнт, який питає знову, отримує новий запит, новий платний виклик моделі й новий запис аудиту. Нове поле тут нічого не змінює.
- **Скасування:** закриття потоку OpenAI закриває нативний потік, тож модель зупиняється, як і раніше. Помилка до першої події тепер є HTTP-помилкою, тож скасовувати нічого.
- **Зміна авторизації:** обидва входи перевіряють токен і роль до читання тіла, і обидва передають робочому процесу того самого читача. Тест Кроку 6 перевіряє, що читач — той самий об'єкт для всіх трьох запитів.

### 8. Відомі обмеження

- **Адаптер обирає мову сам.** Він досі викликає `question_language` для Питання, замість читати `StreamedAnswer.language`. Обидва запускають ту саму функцію на тому самому тексті, тож вони збігаються, і тест це перевіряє. Читання мови з потоку прибрало б дублювання.
- **Суворі сторонні клієнти ламаються.** Клієнт, який відкидає незнайомі ключі, зупиняється на `1.1.0`. Нове правило посібника каже клієнтам так не робити; змусити старих змінитися воно не може.
- **Приклад потоку в посібнику відредаговано вручну.** Його записали наживо в M09-T11. Крок 7 додає до нього `"language":"en"`, а необов'язковий Крок 9 дає змогу записати його заново.

## Крок за кроком

Виконуйте кожну команду з кореня репозиторію. Для інтеграційного набору в Кроці 10 задайте в терміналі URL тестової бази даних:

```bash
export KNOWLEDGE_SERVICE_TEST_DATABASE_URL="$(uv run python scripts/test_database_url.py)"
```

Запускайте проти цієї бази лише одну інтеграційну команду за раз.

### Крок 1 — У цьому кроці коду немає: запишіть інваріант і свої прогнози

Перш ніж щось змінювати, запишіть, що мусить бути правдою і що ви очікуєте побачити. Прогнози ви перевірите в Кроках 6, 8 і 10.

Створіть `docs/evidence/M09-T12-product-interface-gate.md`:

```markdown
# M09-T12 — Product-interface gate evidence

## Invariant

Both transports, `POST /v1/questions` and `POST /openai/v1/chat/completions`
with or without `stream`, call `AnswerStreamer.open` exactly once per
request with the same Question, reader, and request ID; the answer, the
abstention, and the failure are decided only there. The adapter is a client
of the native stream: it reads it with `AnswerEventReader` and decides
nothing. A native-only field reaches native clients and changes no byte an
OpenAI client receives, and every stream written before it still reads.

## Owners

- What to answer, and the audit record: `AnswerStreamer` (`answering.streaming`).
- The stream's rules, for writer and reader: `answering.events`.
- Translation to OpenAI's shapes: `compatibility.chat` and `compatibility.chat_stream`.
- Token, role, and rate limit, before the body: the routes in `app.py`.
- Retries: the client, only when the error says `"retry":"caller"`; the
  adapter never retries.

## Expected failing check

Before the change, `uv run pytest tests/test_product_interface_gate.py -q`
fails with `file or directory not found`, because the file does not exist.

## Predictions

- The reader's rule for `language` is broken so that it refuses the field on every stream. How many unit tests fail:
- The server forgets to pass the language. How many fail:
- In the broken-reader drill, what does "answer stream ended" say:
- Does `docs/api/openapi.json` change, and how:

## Native versus compatible

## Adapter flow

## Broken stream

## New native field

## Design

## Verification

## Review

## Decision

## Reflection
```

**Перевірка:** запустіть очікувану перевірку з помилкою і побачте `ERROR: file or directory not found: tests/test_product_interface_gate.py`. Після двокрапки в кожному прогнозі стоїть ваша відповідь.

### Крок 2 — У цьому кроці коду немає: поясніть нативний і сумісний інтерфейси

Цей крок перекладає Блоки 1 і 2 вашими словами. Пояснити їх — частина того, що перевіряють ворота.

**Дія:** у файлі доказів під `## Native versus compatible` напишіть три короткі абзаци:

1. Що кожен вхід приймає і повертає, за таблицею з Блоку 1.
2. Чому адаптер викликає `AnswerStreamer.open` і читає нативний потік, замість звертатися до моделі сам. Назвіть дві речі, які розійшлися б, якби він так не робив.
3. Чому адаптер притримує текст до рішення, на прикладі з Блоку 2.

**Перевірка:** людина, яка не читала коду, лише з ваших абзаців може сказати, який вхід показує Цитування як дані і чому клієнт OpenAI бачить перші слова пізніше.

### Крок 3 — У цьому кроці коду немає: перемалюйте потік адаптера

В архітектурному документі є діаграма послідовності для нативного потоку, але немає для адаптера. Цей крок додає її, такою, як побудовано.

**Дія 1:** у `docs/architecture.md` знайдіть кінець діаграми `### Answering`: рядок `    Note over API,User: Before the headers a failure is an HTTP error, with Retry-After for 503 or 429. After them it is one error event.` і закривальну огорожу після нього. Одразу після цієї огорожі додайте:

````markdown
#### OpenAI-compatible chat as built in M09

The adapter is a client of the native stream. It opens the same
`AnswerStreamer` as `POST /v1/questions`, reads its events with the
service's own strict `AnswerEventReader`, and only then writes
OpenAI's shapes. The native workflow never learns that the caller
speaks OpenAI.

```mermaid
sequenceDiagram
    participant Client as OpenAI client (Open WebUI)
    participant Adapter as /openai/v1/chat/completions
    participant Streamer as AnswerStreamer (native workflow)
    participant Reader as AnswerEventReader
    Client->>Adapter: model, messages, stream, bearer token
    Adapter->>Adapter: token, ask_questions role, rate limit, then the body
    Adapter->>Adapter: chat_request and question_of: refuse what it cannot honour, newest user message as the Question
    Adapter->>Streamer: open(Question, reader, request_id), exactly as the native route
    Streamer-->>Adapter: native events: metadata (version, request_id, language), text_delta, checking, citation, usage, completion or error
    Adapter->>Reader: feed every event
    alt stream: true
        Adapter-->>Client: role chunk as soon as metadata arrives
        Reader-->>Adapter: StreamedAnswer once the terminal event is read
        alt answered or abstained
            Adapter-->>Client: one content chunk (text with Sources, or the fixed message), stop chunk, usage chunk if asked, [DONE]
        else failed, cut off, or refused by the reader
            Adapter-->>Client: data {"error": ...} and no [DONE]
        end
    else stream: false
        Reader-->>Adapter: StreamedAnswer
        alt answered or abstained
            Adapter-->>Client: 200 chat.completion with the same text and usage
        else failed
            Adapter-->>Client: HTTP error in OpenAI's shape with the native code
        end
    end
    Note over Adapter,Reader: The native language field is read and dropped here: no OpenAI byte carries it.
```
````

Звіряйте діаграму з кодом, поки додаєте її. Порядок перевірок — у `create_chat_completion` у `src/knowledge_service/app.py`; фрагменти — у `ChatChunkStream._translated` у `src/knowledge_service/compatibility/chat_stream.py`.

**Дія 2:** у файлі доказів під `## Adapter flow` напишіть одне речення: де потік адаптера і нативний потік однакові, а де розходяться.

**Перевірка:** `make docs-check` проходить. Кожна стрілка діаграми називає функцію чи повідомлення, які можна знайти в коді.

### Крок 4 — Крок із кодом: поле в правилах потоку

**Простими словами:** ця зміна вчить книгу правил потоку новому полю. Записувач навчається класти мову в першу подію і відкидати мову, яку не вміє назвати. Читач навчається приймати поле, пам'ятати його у відновленій Відповіді і відкидати його в будь-якому написанні, яке записувач не використав би. Потоки без поля читаються точно як раніше.

| Частина | Що робить |
|---|---|
| докстрінг модуля | описує поле і правило «додане поле зберігає версію» |
| `_NAMED` | дві мови, які потік може назвати, з їхніми кодами |
| `MetadataData.language` | необов'язкове поле, яке пропускається в байтах, коли воно порожнє |
| `StreamedAnswer.language` | мова, яку відновив клієнт; None від старішого сервера |
| `_Rules` | зберігає його; відкидає його в потоці версії 1 |
| `AnswerEventWriter.metadata` | приймає `language`, відкидає все, крім англійської чи української |

Усі правки — у `src/knowledge_service/answering/events.py`.

**4a.** У докстрінгу модуля замініть пункт `metadata first`:

```text
- **`metadata` first.** Exactly once: the protocol version and the
  request ID. A request that fails before it is an HTTP error, not a
  stream.
```

на:

```text
- **`metadata` first.** Exactly once: the protocol version, the
  request ID, and, from servers since M09-T12, the `language` the server
  picked for the Question, `en` or `uk`, which an abstention's message
  is written in. Error messages have one language. A request that fails
  before it is an HTTP error, not a stream.
- **An added field keeps the version.** `language` is optional for the
  reader, so a stream from an older server still reads, and a client
  that ignores keys it does not know reads the new one. This reader
  accepts only the writer's spelling, so it learned the field in the
  same release as the writer. A version `1` stream with `language` is
  refused: no such server existed.
```

**4b.** Після `MAX_TOKENS = 2**53 - 1` додайте дві мови, які потік може назвати. Словник дає кожній її точний код, який бачить перевірка типів:

```python
# The languages `question_language` picks for a Question, as the stream names them.
_NAMED: dict[Language, Literal["en", "uk"]] = {
    Language.ENGLISH: "en",
    Language.UKRAINIAN: "uk",
}
```

**4c.** Замініть `MetadataData` на:

```python
class MetadataData(BaseModel):
    """The first event: which protocol, which request, and which language."""

    model_config = _STRICT

    version: Literal["1", "2"]
    request_id: str
    # Left out when None, so a stream without it keeps its old spelling.
    language: Literal["en", "uk"] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
```

`exclude_if` — опція Pydantic (з 2.11; у цьому проєкті 2.13): коли вона повертає True для значення, `model_dump` пропускає ключ. Блок 5 пояснює, чому так старі потоки лишаються читабельними.

**4d.** У `StreamedAnswer` доповніть докстрінг і додайте поле останнім. Воно має значення за замовчуванням, тож код, що будує `StreamedAnswer` без нього, працює далі:

```python
    `text` and `citations` are empty unless `ANSWERED`; `message` is the
    fixed message to show instead when `ABSTAINED` or `FAILED`. `language`
    is the one `metadata` named; None from a server that named none.
    """
```

```python
    message: str | None = field(repr=False)
    language: Language | None = None
```

**4e.** У `_Rules.__init__` після `self.request_id: UUID | None = None` додайте:

```python
        self.language: Language | None = None
```

У `_Rules._take` замініть випадок `MetadataData` на:

```python
            case MetadataData():
                # Version 1 had no such field.
                if data.version == _FIRST_VERSION and data.language is not None:
                    raise InvalidEventStream(StreamDefect.MALFORMED)
                self.request_id = _request_id(data.request_id)
                self.version = data.version
                if data.language is not None:
                    self.language = Language(data.language)
```

У `_Rules._result` передайте його далі, після `message=message,`:

```python
            language=self.language,
```

**4f.** Замініть `AnswerEventWriter.metadata` на:

```python
    def metadata(self, *, language: Language | None = None) -> bytes:
        """The first event; the server always names the `language`.

        Without one it is spelled as servers wrote it before M09-T12.
        """
        named: Literal["en", "uk"] | None = None
        if language is not None:
            if type(language) is not Language or language not in _NAMED:
                raise InvalidEventStream(StreamDefect.MALFORMED)
            named = _NAMED[language]
        return self._write(
            EventName.METADATA,
            lambda: MetadataData(
                version=EVENT_PROTOCOL_VERSION,
                request_id=str(self._request_id),
                language=named,
            ),
        )
```

Перевірка виконується до `_write`, тож відкинутий виклик нічого не змінює, і наступний виклик досі є подією 0. `type(language) is not Language` відкидає і звичайний рядок `"en"`: довіра є лише власному значенню сервера. Аргумент лише іменований і необов'язковий, тож 17 наявних тестів, що викликають `writer.metadata()`, і далі пишуть старе написання.

**Перевірка:**

```bash
uv run pytest tests/test_answer_events.py tests/test_compatible_chat_stream.py -q
uv run pyright src/knowledge_service/answering/events.py
```

Усі тести проходять: ніщо, що працювало раніше, не змінилося. Pyright показує `0 errors`.

### Крок 5 — Крок із кодом: сервер називає мову, до заголовків

**Простими словами:** ця зміна змушує сервер справді надсилати поле. Вона також переносить побудову першої події на час до початку відповіді. Якщо цю подію колись буде відкинуто, клієнт отримає звичайну відповідь з помилкою, а журнал скаже, що запит не вдався. Без перенесення з'єднання обірвалося б, а журнал сказав би, що клієнт пішов.

| Частина | Що робить |
|---|---|
| `open` | обирає мову, будує записувача і першу подію всередині блоку, чиї помилки є HTTP-помилками |
| `_Plan` | отримує мову, обчислену один раз |
| `_events` | отримує записувача і першу подію і надсилає цю подію першою |

Усі правки — у `src/knowledge_service/answering/streaming.py`, у `AnswerStreamer`.

**5a.** У `open`, наприкінці блоку `try`, після:

```python
            if context is not None:
                span.evidence = tuple(item.text for item in context.evidence.items)
```

додайте:

```python
            language = question_language(question.text)
            # The first event is built before the headers, so a refusal is
            # still an HTTP error, recorded as failed, not a broken stream.
            writer = AnswerEventWriter(request_id)
            first = writer.metadata(language=language)
```

**5b.** У виклику `_Plan(...)` нижче замініть `language=question_language(question.text),` на:

```python
            language=language,
```

а рядок повернення замініть на:

```python
        return AnswerStream(self._events(plan, writer, first, span), span)
```

**5c.** Замініть початок `_events`:

```python
    async def _events(self, plan: _Plan, span: _Span) -> AsyncGenerator[bytes]:
        writer = AnswerEventWriter(plan.request_id)
        finished: FinishedAnswer | None = None
```

на:

```python
    async def _events(
        self, plan: _Plan, writer: AnswerEventWriter, first: bytes, span: _Span
    ) -> AsyncGenerator[bytes]:
        finished: FinishedAnswer | None = None
```

і на кілька рядків нижче замініть `yield writer.metadata()` на:

```python
            yield first
```

Блок `except Exception`, що вже йде після `try` в `open`, обробляє відкинуту першу подію: він класифікує помилку, записує потік як `failed` і кидає її далі. Кожен маршрут уже перетворює це на HTTP-помилку, тож маршрути не змінюються.

**Перевірка:**

```bash
uv run pytest tests/test_streaming.py tests/test_stream_failures.py tests/test_answering_gate.py tests/test_compatible_chat.py tests/test_compatible_chat_stream.py -q
```

Усі тести проходять. Ці набори відновлюють потік читачем, тож доводять, що нова перша подія сервера й далі читається.

### Крок 6 — Крок із кодом: тести воріт

**Простими словами:** цей файл тримає обіцянки воріт у вигляді тестів. Він перевіряє, що сервер називає правильну мову, що кожне написання, якого записувач не використав би, відкидається, і що старі потоки досі читаються. Він перевіряє, що клієнт OpenAI отримує ті самі байти з полем і без нього і що всі три способи запитати доходять до одного робочого процесу рівно один раз. Нарешті, він перевіряє, як зламаний потік виглядає з боку адаптера, і що відкинута перша подія є відповіддю з помилкою, записаною як `failed`.

| Група | Що доводить |
|---|---|
| Поле в нативному потоці | англійська й українська названі правильно; версія лишається `2`; старі потоки читаються; десять хибних написань відкидаються; записувач відкидає те, чого не вміє назвати; поле читається однаково, хоч як поділено байти |
| Адаптер OpenAI без змін | фрагменти потоку і відповідь без потоку однакові до байта з полем і без нього |
| Обидва транспорти, один робочий процес | три запити, три виклики `open`, той самий текст, ідентифікатори запитів і читач; та сама Відповідь на обох входах; мова збігається із заголовком «Джерела»; слово `language` ніколи не доходить до клієнта OpenAI |
| Діагностика зламаного потоку | відкинута перша подія дає одну подію помилки, без `[DONE]`, і обидва рядки журналу; помилка ніколи не цитує значення; перша подія, яку відкинув записувач, — це HTTP 500, записаний як `failed` |

`Opened` — це справжній `AnswerStreamer` з `test_streaming.streamer`, з методом `open`, який записує, про що його спитали, а потім виконує справжню роботу. Він перевикористовує частини, які збирає `streamer`, замість повторювати їх.

Створіть `tests/test_product_interface_gate.py`:

```python
"""The M09 gate: one workflow behind both transports; a native-only field.

The native `metadata` event now names the `language` picked for the Question.
These tests hold three promises: both transports open the same native
workflow once per request; the field reaches a native client and changes
nothing an OpenAI client receives; and every stream written before it still
reads.
"""

import json
import logging
from typing import Any
from uuid import UUID

import httpx
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from knowledge_service.access import AuthorizationContext
from knowledge_service.answering.events import (
    AnswerEventReader,
    AnswerEventWriter,
    InvalidEventStream,
    StreamDefect,
    StreamOutcome,
)
from knowledge_service.answering.streaming import AnswerStream, AnswerStreamer
from knowledge_service.app import create_app
from knowledge_service.compatibility.chat import chat_completion, completion_id
from knowledge_service.compatibility.models import CompatibleModel
from knowledge_service.contracts import Question
from knowledge_service.identity.context import Authenticator
from knowledge_service.language import Language
from test_answer_events import REQUEST_ID, answer_stream, blocks, read, refused
from test_authorization_context import POLICY, Verifier
from test_compatible_chat import ASK, TOKENS, Recording, post
from test_compatible_chat_stream import (
    CREATED,
    NativeEvents,
    chunk_stream,
    strict_reply,
)
from test_streaming import QUESTION, chunks, rebuilt, streamer

UKRAINIAN = Question(text="Скільки днів щорічної відпустки?")


def with_language(stream: list[bytes], language: str) -> list[bytes]:
    """The same stream, its `metadata` naming `language` as the writer does."""
    head, rest = stream[0], stream[1:]
    assert head == AnswerEventWriter(REQUEST_ID).metadata()
    return [AnswerEventWriter(REQUEST_ID).metadata(language=Language(language)), *rest]


# --- The field, on the native stream --------------------------------------------------


@pytest.mark.parametrize(
    ("question", "language"),
    [(QUESTION, "en"), (UKRAINIAN, "uk")],
    ids=["english", "ukrainian"],
)
async def test_the_server_names_the_language_of_the_question(
    question: Question, language: str
) -> None:
    sent = await chunks(streamer(Recording()), question)

    (_, metadata) = blocks(sent)[0]
    assert metadata["language"] == language
    assert list(metadata) == ["version", "request_id", "language"]
    assert rebuilt(sent).language is Language(language)


def test_the_field_keeps_version_2() -> None:
    (_, metadata) = blocks(with_language(answer_stream(), "uk"))[0]

    assert metadata["version"] == "2"


def test_a_stream_without_the_field_still_reads_and_names_no_language() -> None:
    old = answer_stream()
    new = with_language(old, "en")

    before, after = read(*old), read(*new)

    assert before.language is None
    assert after.language is Language.ENGLISH
    assert (before.outcome, before.text, before.citations, before.usage) == (
        after.outcome,
        after.text,
        after.citations,
        after.usage,
    )


def metadata_block(data: str) -> bytes:
    return f"id: 0\nevent: metadata\ndata: {data}\n\n".encode()


ID = f'"request_id":"{REQUEST_ID}"'


@pytest.mark.parametrize(
    "data",
    [
        f'{{"version":"2",{ID},"language":null}}',
        f'{{"version":"2",{ID},"language":"mixed"}}',
        f'{{"version":"2",{ID},"language":"unknown"}}',
        f'{{"version":"2",{ID},"language":"EN"}}',
        f'{{"version":"2",{ID},"language":""}}',
        f'{{"version":"2",{ID},"language":1}}',
        f'{{"version":"2","language":"en",{ID}}}',
        f'{{"version":"2",{ID},"language":"en","language":"uk"}}',
        f'{{"version":"2",{ID},"language":"\\u0065n"}}',
        f'{{"version":"1",{ID},"language":"en"}}',
    ],
    ids=[
        "null",
        "mixed",
        "unknown",
        "upper-case",
        "empty",
        "number",
        "other-order",
        "twice",
        "escaped",
        "version-1",
    ],
)
def test_a_language_the_server_never_writes_is_refused(data: str) -> None:
    rest = answer_stream()[1:]

    assert refused(metadata_block(data), *rest) is StreamDefect.MALFORMED


@pytest.mark.parametrize(
    "language",
    [Language.MIXED, Language.UNKNOWN, "en", "uk", object()],
    ids=["mixed", "unknown", "str-en", "str-uk", "object"],
)
def test_the_writer_refuses_a_language_it_cannot_name(language: Any) -> None:
    writer = AnswerEventWriter(REQUEST_ID)

    with pytest.raises(InvalidEventStream) as caught:
        writer.metadata(language=language)

    assert caught.value.defect is StreamDefect.MALFORMED
    # A refused event changes nothing: the first event is still metadata.
    assert writer.metadata(language=Language.UKRAINIAN).startswith(b"id: 0\n")


@settings(max_examples=60, deadline=None)
@given(
    language=st.sampled_from(["en", "uk"]),
    cuts=st.lists(st.integers(min_value=0, max_value=4000), max_size=8),
)
def test_the_field_reads_the_same_however_the_bytes_are_split(
    language: str, cuts: list[int]
) -> None:
    whole = b"".join(with_language(answer_stream(), language))
    points = sorted({min(cut, len(whole)) for cut in cuts})
    pieces = [
        whole[a:b] for a, b in zip([0, *points], [*points, len(whole)], strict=True)
    ]

    assert read(*pieces).language is Language(language)


# --- The OpenAI adapter, unchanged ----------------------------------------------------


@pytest.mark.parametrize("language", ["en", "uk"])
async def test_the_streamed_chunks_are_the_same_bytes_with_or_without_the_field(
    language: str,
) -> None:
    old = answer_stream()
    new = with_language(old, language)

    async def translated(native: list[bytes]) -> bytes:
        stream = chunk_stream(NativeEvents(native), include_usage=True)
        try:
            return b"".join([chunk async for chunk in stream])
        finally:
            await stream.aclose()

    assert await translated(new) == await translated(old)


@pytest.mark.parametrize("language", ["en", "uk"])
def test_the_completion_is_the_same_with_or_without_the_field(language: str) -> None:
    old = read(*answer_stream())
    new = read(*with_language(answer_stream(), language))

    def completion(answer: Any) -> str:
        return chat_completion(
            answer, model=CompatibleModel(), created=CREATED, language=Language.ENGLISH
        ).model_dump_json()

    assert completion(new) == completion(old)


# --- Both transports, one workflow ----------------------------------------------------


class Opened(AnswerStreamer):
    """The real native workflow, keeping what each `open` was asked."""

    def __init__(self, model: Recording) -> None:
        # The parts `test_streaming.streamer` wires, taken over as they are.
        self.__dict__.update(streamer(model).__dict__)
        self.calls: list[tuple[str, AuthorizationContext, UUID]] = []

    async def open(
        self, question: Question, *, reader: AuthorizationContext, request_id: UUID
    ) -> AnswerStream:
        self.calls.append((question.text, reader, request_id))
        return await super().open(question, reader=reader, request_id=request_id)


def app_over(answering: Opened) -> Any:
    return create_app(
        streamer=answering, authenticator=Authenticator(Verifier(TOKENS), POLICY)
    )


async def native(app: Any, text: str, request_id: str) -> httpx.Response:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://t"
    ) as http:
        return await http.post(
            "/v1/questions",
            json={"text": text},
            headers={"Authorization": "Bearer user-token", "X-Request-ID": request_id},
        )


IDS = [f"00000000-0000-0000-0000-0000000001{n:02x}" for n in range(3)]


async def test_every_transport_opens_the_one_workflow_once() -> None:
    answering = Opened(Recording())
    app = app_over(answering)

    on_native = await native(app, QUESTION.text, IDS[0])
    on_chat = await post(app, ASK, headers={"X-Request-ID": IDS[1]})
    on_stream = await post(
        app, {**ASK, "stream": True}, headers={"X-Request-ID": IDS[2]}
    )

    assert [r.status_code for r in (on_native, on_chat, on_stream)] == [200] * 3
    assert [(text, UUID(str(rid))) for text, _, rid in answering.calls] == [
        (QUESTION.text, UUID(request_id)) for request_id in IDS
    ]
    # One verified User, the same reader on every transport.
    assert len({reader for _, reader, _ in answering.calls}) == 1


async def test_both_transports_answer_with_the_one_answer() -> None:
    app = app_over(Opened(Recording()))

    on_native = rebuilt([(await native(app, QUESTION.text, IDS[0])).content])
    on_chat = (await post(app, ASK)).json()["choices"][0]["message"]["content"]

    assert on_native.outcome is StreamOutcome.ANSWERED
    assert on_chat.startswith(on_native.text + "\n\n**Sources**")


async def test_the_native_language_matches_the_adapters_sources_heading() -> None:
    app = app_over(Opened(Recording()))
    asked = {**ASK, "messages": [{"role": "user", "content": UKRAINIAN.text}]}

    on_native = rebuilt([(await native(app, UKRAINIAN.text, IDS[0])).content])
    on_stream = strict_reply((await post(app, {**asked, "stream": True})).content)

    assert on_native.language is Language.UKRAINIAN
    assert "**Джерела**" in on_stream.content


async def test_the_field_never_reaches_an_openai_client() -> None:
    app = app_over(Opened(Recording()))

    on_chat = await post(app, ASK)
    on_stream = await post(app, {**ASK, "stream": True})

    for raw in (on_chat.content, on_stream.content):
        assert b"language" not in raw
    assert "content-language" not in on_chat.headers
    assert "content-language" not in on_stream.headers


# --- Diagnose a broken stream ---------------------------------------------------------


def records(caplog: pytest.LogCaptureFixture, message: str) -> list[logging.LogRecord]:
    return [r for r in caplog.records if r.getMessage().startswith(message)]


async def test_a_metadata_event_the_reader_refuses_is_a_failed_chat_stream(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    broken = [
        metadata_block(f'{{"version":"2",{ID},"language":"mixed"}}'),
        *answer_stream()[1:],
    ]

    stream = chunk_stream(NativeEvents(broken))
    try:
        sent = [chunk async for chunk in stream]
    finally:
        await stream.aclose()

    # Not even the role chunk: one error event, and no [DONE].
    (only,) = sent
    assert only.startswith(b"data: ")
    assert only.endswith(b"\n\n")
    error = json.loads(only.removeprefix(b"data: "))["error"]
    assert error["code"] == "internal_error"
    (unusable,) = records(caplog, "native answer stream unusable")
    assert unusable.getMessage().endswith("InvalidEventStream")
    (ended,) = records(caplog, "chat stream ended")
    assert ended.chat_stream == {  # type: ignore[attr-defined]
        "completion_id": completion_id(REQUEST_ID),
        "outcome": "failed",
    }


def test_the_reader_names_the_defect_and_never_the_value() -> None:
    reader = AnswerEventReader()

    with pytest.raises(InvalidEventStream) as caught:
        reader.feed(metadata_block(f'{{"version":"2",{ID},"language":"SECRET"}}'))

    assert caught.value.defect is StreamDefect.MALFORMED
    assert "SECRET" not in str(caught.value)
    assert caught.value.__cause__ is None


@pytest.mark.parametrize("stream", [False, True], ids=["native", "chat-stream"])
async def test_a_first_event_the_writer_refuses_is_an_http_error_recorded_as_failed(
    stream: bool, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)

    def refuse(self: AnswerEventWriter, *, language: Language | None = None) -> bytes:
        raise InvalidEventStream(StreamDefect.MALFORMED)

    monkeypatch.setattr(AnswerEventWriter, "metadata", refuse)
    app = app_over(Opened(Recording()))

    if stream:
        response = await post(app, {**ASK, "stream": True})
        code = response.json()["error"]["code"]
    else:
        response = await native(app, QUESTION.text, IDS[0])
        code = response.json()["code"]

    # Nothing was sent yet, so it is a plain HTTP error, not a cut stream.
    assert (response.status_code, code) == (500, "internal_error")
    (ended,) = records(caplog, "answer stream ended")
    record = ended.answer_stream  # type: ignore[attr-defined]
    assert (record["outcome"], record["failure"]) == ("failed", "InvalidEventStream")
```

**Перевірка:**

```bash
uv run pytest tests/test_product_interface_gate.py -q
```

Ви бачите `32 passed`. Щоб побачити, що останній тест захищає Крок 5, ненадовго скасуйте Крок 5 (`git stash push src/knowledge_service/answering/streaming.py`), запустіть `uv run pytest tests/test_product_interface_gate.py -q -k first_event` і побачте `2 failed`. Поверніть зміну через `git stash pop` і знову побачте `32 passed`. Під `## Verification` запишіть обидва числа.

### Крок 7 — Крок із кодом: опублікований контракт

**Простими словами:** поле є частиною публічного контракту, тож версія контракту, його посібник і тести мусять про це казати. Версія переходить з `1.0.0` на `1.1.0`, бо додано поле. Посібник показує поле в прикладах потоків і отримує п'яте правило для клієнтів: ігноруйте поля, яких не знаєте. Архітектурний документ каже, що це за поле і чому адаптер його відкидає.

**7a.** У `src/knowledge_service/api_routes.py` змініть:

```python
API_VERSION = "1.0.0"
```

на:

```python
API_VERSION = "1.1.0"
```

Потім перегенеруйте файл контракту:

```bash
make openapi
git diff docs/api/openapi.json
```

Різниця — один рядок, `"version": "1.0.0"` на `"version": "1.1.0"`. Подій потоку в OpenAPI немає (відоме обмеження M09-T11), тож більше нічого не змінюється.

**7b.** У `docs/api/README.md`:

- У другому абзаці змініть `version `1.0.0`` на `version `1.1.0``.
- В обох прикладах потоків, `answer-stream` і `error-stream`, додайте поле до рядка `metadata`. Перший стає таким:

```text
data: {"version":"2","request_id":"3f2a9c4e-1b7d-4e8a-9f60-2c5d8e1a7b34","language":"en"}
```

а другий:

```text
data: {"version":"2","request_id":"6f1c2b8e-4d3a-4b5e-9c7d-2a1b3c4d5e6f","language":"en"}
```

- У таблиці подій замініть рядок `metadata` на:

```markdown
| `metadata` | exactly 1, first | the protocol `version` (`"2"`), the `request_id`, and the `language` picked for the Question, `"en"` or `"uk"`: an abstention's `message` is in it |
```

- Замініть `A client must follow four rules:` і перше правило на:

```markdown
A client must follow five rules:

- **Check the version.** Stop at a `metadata` version you do not know.
- **Ignore fields you do not know.** A new field inside an event keeps the
  version and raises the API's minor number. `language` came this way in
  `1.1.0`; a server older than that sends no `language`. A client that
  refuses unknown fields stops at such a change.
```

**7c.** У `tests/test_api_contract.py` додайте імпорт після імпорту `AuthenticationError`:

```python
from knowledge_service.language import Language
```

а в `test_the_example_answer_stream_is_one_a_client_reads_as_answered`, після перевірки `version`:

```python
    assert answer.language is Language.ENGLISH
```

**7d.** У `docs/architecture.md`:

- У реченні про `API_VERSION` змініть `` (`1.0.0`, `` на `` (`1.1.0`, ``.
- Наприкінці абзацу, що закінчується на `failure has no list.` (абзац розділу про адаптер, де Цитування стають Markdown), додайте новий абзац:

```markdown
The native `metadata` event names the `language` the server picked for
the Question, `en` or `uk` (M09-T12): an abstention's message is in it;
error messages have one language. It is a native field: the adapter
reads it and writes nothing of it, so an OpenAI client receives the same
bytes with or without it. An added field keeps the stream's `version`
`2` and raises the API's minor number, on the rule that a client ignores
fields it does not know. `AnswerEventReader` accepts only the writer's
spelling, so it changes in the same release as the writer; a client
built the same strict way must upgrade too.
```

**Перевірка:**

```bash
uv run pytest tests/test_api_contract.py -q
make docs-check
```

Обидві проходять. Тест контракту тепер не проходить, якщо приклад потоку в посібнику втратить поле або якщо `openapi.json` і застосунок розійдуться.

### Крок 8 — У цьому кроці коду немає: діагностуйте зламаний потік і зламайте навмисно

Цей крок робить те, що описав Блок 3: ламає потік, читає журнали і знаходить причину. Потім він ламає ще три рядки, щоб побачити, який тест захищає кожен із них.

**Дія 1 — невеликий скрипт для діагностики.** Збережіть його поза репозиторієм, наприклад як `/tmp/diagnose_stream.py`. Він ставить одне Питання на кожному вході поверх тестових підробок, тож нічого не оплачується, і друкує два записи журналу та те, що отримав кожен клієнт:

```python
"""Ask one Question on each door over the test fakes; print what each saw."""

import asyncio
import logging
import re
import sys

sys.path.insert(0, "tests")

from test_compatible_chat import ASK, Recording, post
from test_product_interface_gate import IDS, Opened, app_over, native
from test_streaming import QUESTION


class Show(logging.Handler):
    """Print each record's message and the fields that say how it ended."""

    def emit(self, record: logging.LogRecord) -> None:
        fields: dict[str, object] = {}
        for name in ("answer_stream", "chat_stream"):
            for key in ("outcome", "failure"):
                value = getattr(record, name, {}).get(key, "-")
                if value != "-":
                    fields[key] = value
        print(f"  log: {record.getMessage()} {fields}")


def first_line(body: str) -> str:
    """The first `data:` line of a stream, or the whole body of an error."""
    lines = [line for line in body.splitlines() if line.startswith("data: ")]
    shown = lines[0] if lines else body
    # The creation time changes on every run.
    return re.sub(r'"created":[0-9]+', '"created":...', shown)[:110]


async def main() -> None:
    logger = logging.getLogger("knowledge_service")
    logger.addHandler(Show())
    logger.setLevel(logging.INFO)
    app = app_over(Opened(Recording()))
    print("native POST /v1/questions:")
    response = await native(app, QUESTION.text, IDS[0])
    print(f"  status {response.status_code}: {first_line(response.text)}")
    print("OpenAI POST /openai/v1/chat/completions, stream: true:")
    response = await post(
        app, {**ASK, "stream": True}, headers={"X-Request-ID": IDS[1]}
    )
    print(f"  status {response.status_code}: {first_line(response.text)}")


asyncio.run(main())
```

Запустіть його з кореня репозиторію, де він знайде `tests/`:

```bash
uv run python /tmp/diagnose_stream.py
```

Коли код справний, ви бачите:

```text
native POST /v1/questions:
  log: answer stream started {}
  log: support check finished {}
  log: answer stream ended {'outcome': 'completed', 'failure': None}
  status 200: data: {"version":"2","request_id":"00000000-0000-0000-0000-000000000100","language":"en"}
OpenAI POST /openai/v1/chat/completions, stream: true:
  log: answer stream started {}
  log: support check finished {}
  log: answer stream ended {'outcome': 'completed', 'failure': None}
  log: chat stream ended {'outcome': 'completed'}
  status 200: data: {"id":"chatcmpl-00000000000000000000000000000101","object":"chat.completion.chunk","created":...,"model"
```

Нативна перша подія несе `"language":"en"`. Обидва записи кажуть `completed`.

**Дія 2 — зламайте читача.** У `_Rules._take` у `src/knowledge_service/answering/events.py` змініть:

```python
                if data.version == _FIRST_VERSION and data.language is not None:
```

на:

```python
                if data.language is not None:
```

Тепер правила відкидають поле в кожному потоці: це стан читача, якого цьому полю так і не навчили. Запустіть скрипт знову:

```text
native POST /v1/questions:
  log: answer stream started {}
  log: answer stream ended {'outcome': 'failed', 'failure': 'InvalidEventStream'}
  status 500: {"code":"internal_error","message":"An internal error occurred","request_id":"00000000-0000-0000-0000-00000000
OpenAI POST /openai/v1/chat/completions, stream: true:
  log: answer stream started {}
  log: answer stream ended {'outcome': 'failed', 'failure': 'InvalidEventStream'}
  log: chat completion failed: InvalidEventStream {}
  status 500: {"error":{"message":"An internal error occurred","type":"server_error","param":null,"code":"internal_error"}}
```

Читайте це як Блоки 3 і 6. Жоден вхід не отримав потоку: обидва отримали звичайний HTTP 500 у власній формі помилки. На обох входах нативний запис каже `failed` з `InvalidEventStream`, а адаптер додає `chat completion failed: InvalidEventStream`. Це вказує на правила подій, а не на модель чи базу даних: сервер не зміг навіть збудувати власну першу подію, бо записувач і читач ділять одну книгу правил. До Кроку 5 та сама поломка обірвала б з'єднання і записала б `cancelled`.

Запустіть модульні тести з поломкою на місці:

```bash
uv run pytest -m "not integration and not live" -q
```

Ви бачите `143 failed, 3961 passed, 999 deselected`. Не проходить майже кожен тест, що передає Відповідь потоком, на обох входах. Скасуйте поломку.

**Дія 3 — три менші поломки.** Зробіть кожну зміну, запустіть ту саму команду, запишіть число і скасуйте зміну перед наступною.

| Поломка | Де | Зміна | Результат |
|---|---|---|---|
| Сервер забуває поле | `streaming.py`, `open` | `first = writer.metadata(language=language)` на `first = writer.metadata()` | `3 failed`: два тести мови і тест «Джерела» |
| `null` записано явно | `events.py`, `MetadataData` | приберіть `exclude_if=lambda value: value is None` (лишіть `default=None`) | `2 failed`: задокументований текстовий формат і тест хибних написань |
| Прибрано перевірку версії 1 | `events.py`, `_take` | `if data.version == _FIRST_VERSION and data.language is not None:` на `if False:` | `1 failed`: тест хибних написань, випадок `version-1` |

Друга поломка тиха. Записувач тепер пише першу подію старого стилю з `"language":null`, і читач її приймає, бо порівнює з тим самим записувачем. Потік від старішого сервера, де такого ключа немає, тепер відкидається. Помічає це лише тест, що закріплює задокументовані байти.

**Перевірка:** після останнього скасування `uv run pytest -m "not integration and not live" -q` дає `4104 passed, 999 deselected`. Під `## Broken stream` запишіть вивід скрипта у справному і зламаному стані і що саме в журналах підказало, де зламалося. Під `## Verification` поставте чотири числа поруч зі своїми прогнозами з Кроку 1.

### Крок 9 — У цьому кроці коду немає: необов'язковий живий запуск

Цей крок необов'язковий. Він показує поле на справжньому сервісі з демо-корпусом ціною двох невеликих викликів моделі. Йому потрібен стек з M09-T08: Keycloak, Redis, демо-база і ключ OpenAI. Зупиніть будь-який процес API, що вже працює на порту 8000, потім запустіть свій через `make api` в одному терміналі.

**Дія:** у другому терміналі поставте те саме Питання на обох входах:

```bash
API=http://127.0.0.1:8000
TOKEN="$(make -s token WHO=alice)"
curl -s -N -X POST "$API/v1/questions" -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"text":"How long does a VPN session last?"}' | head -3
curl -s -X POST "$API/openai/v1/chat/completions" -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"model":"knowledge-base","messages":[{"role":"user","content":"How long does a VPN session last?"}]}' | grep -c language
```

**Перевірка:** третій рядок нативного потоку — подія `metadata` з `"language":"en"`. Друга команда друкує `0`: слово не доходить до відповіді OpenAI. Термінал API показує два рядки `answer stream started`, по одному на вхід. Під `## Verification` запишіть рядок metadata і вартість. Якщо рядок metadata відрізняється від прикладу в посібнику лише ідентифікатором запиту, ручна правка прикладу в Кроці 7 правильна.

### Крок 10 — У цьому кроці коду немає: ворота, докази і прогрес

Цей крок доводить, що весь репозиторій і далі працює, а потім фіксує ворота.

**Дія 1:** запустіть усі ворота одні за одними:

```bash
make format-check
make lint
make typecheck
make test-unit
make test-integration
make docs-check
git diff --check
```

`make test-unit` дає `4104 passed, 999 deselected`. `make test-integration` дає `991 passed`, стільки ж, скільки в M09-T11, бо цей урок не додає інтеграційних тестів. Набори потоку, аудиту, Цитувань і авторизації читають нову першу подію з потоків на справжньому PostgreSQL. (Під час підготовки цього посібника копія без локальних секретів Keycloak дала `941 passed, 50 skipped`; ці 50 — тести Keycloak, які на вашій машині виконуються.)

**Дія 2:** заповніть решту файлу доказів:

- `## New native field`: що таке `language`, його шлях (таблиця з Блоку 4), чому версія лишається `2`, а мінорне число зростає (Блок 5), і ціна для суворих клієнтів.
- `## Design`: змінені файли.
- `## Verification`: команди і числа з Кроків 4–10.
- `## Review`: Блок 6 у форматі «що зламалося, що робимо тепер», дві правки формулювань із рецензії (поле називає мову повідомлення про відмову, а не кожного фіксованого повідомлення; читач суворий, тож «додавальна» зміна справджується лише для клієнтів, які ігнорують незнайомі ключі) і відомі обмеження з Блоку 8.
- `## Decision`: чому обидва входи викликають один робочий процес і що спростувало б дизайн: транспорт, що відповідає без `AnswerStreamer.open`, байт OpenAI, який змінюється разом із нативним полем, або старий потік, який більше не читається.
- `## Reflection`: ваші відповіді на питання для роздумів нижче.

**Дія 3:** у `docs/curriculum/PROGRESS.md` додайте рядок `completed` для M09-T12 з посиланням на докази і зробіть наступним незаблокованим завданням M10-T01. У файлі завдання M09-T12 поставте `status: completed`.

**Перевірка:** усі ворота проходять, і `make docs-check` проходить після змін у записах.

## Питання для роздумів

1. Open WebUI показує завершену відповідь, але запис аудиту для цього запиту каже, що він не вдався. Як за двома рядками журналу з Блоку 3 з'ясувати, яка сторона має рацію, і що могло б змусити їх розійтися?
2. Користувач ставить Питання, закриває вкладку і питає знову. Скільки викликів моделі й записів аудиту це дає на кожному вході, і чому другий запит не може продовжити перший?
3. Адміністратор забирає в Аліси роль `user`, поки її потік OpenAI ще триває. Що станеться з цим потоком і що станеться з її наступним запитом на кожному вході?
4. Ми лишили потік на версії `2` і підняли контракт до `1.1.0`. Опишіть клієнта, якого цей вибір ламає, і поясніть, чому ми все одно віддали йому перевагу перед версією `3`.
5. Припустімо, адаптер звертався б до моделі напряму, замість відкривати нативний потік. Назвіть дві перевірки, які йому довелося б скопіювати, і опишіть, як копії могли б непомітно розійтися.
6. Який тест цього уроку ви запустили б першим після чергової зміни події `metadata`, і чому саме його?

## Контрольний список завершення

- [ ] Файл доказів має інваріант, власників, очікувану перевірку з помилкою і ваші прогнози, записані до будь-яких змін.
- [ ] `## Native versus compatible` пояснює, що кожен вхід приймає і повертає, чому адаптер читає нативний потік і чому притримує текст.
- [ ] `docs/architecture.md` має діаграму чату, сумісного з OpenAI, звірену з кодом.
- [ ] `events.py` пише і читає `language`; старі потоки читаються; перевірка Кроку 4 проходить.
- [ ] `streaming.py` будує першу подію в `open`; перевірка Кроку 5 проходить.
- [ ] `tests/test_product_interface_gate.py` дає `32 passed`, а зі скасованим Кроком 5 — `2 failed`.
- [ ] `API_VERSION` дорівнює `1.1.0`, `openapi.json` перегенеровано, посібник API показує поле і п'яте правило для клієнтів, а тест контракту це перевіряє.
- [ ] Скрипт діагностики показує справний і зламаний вивід; чотири навмисні поломки дали числа з Кроку 8.
- [ ] Усі ворота проходять.
- [ ] M09-T12 записано як завершене, а наступне завдання — M10-T01.

Коли зробите крок, поділіться своїм кодом, виводом чи помилками, і я їх перегляну.
