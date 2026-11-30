# M09-T06 — Адаптувати стримінгові chat completions

Англійська версія: [M09-T06-adapt-streaming-chat-completions.md](M09-T06-adapt-streaming-chat-completions.md)

Завдання: [M09-T06 — Adapt streaming chat completions](../curriculum/milestones/M09-product-interfaces/M09-T06-adapt-streaming-chat-completions.md)

## Що ви зробите

Після цього уроку OpenAI-клієнт зможе отримувати відповідь стримом. У M09-T05 адаптер відповідав на `POST /openai/v1/chat/completions` одним JSON-тілом і відхиляв `stream: true`. Open WebUI за замовчуванням просить стрим, тож поки не міг користуватися адаптером. Тепер адаптер приймає `stream: true` і відповідає у стримінговому форматі OpenAI. Цей стрим будується з того самого нативного потоку подій, який надсилає `POST /v1/questions`.

Цей урок містить програмування. Кроки 2–7 пишуть код і тести; кроки 1, 8, 9 і 10 — ні.

Конкретний приклад. Клієнт надсилає запит із T05 і ще два поля:

```text
POST /openai/v1/chat/completions
Authorization: Bearer eyJhbGciOi...
{"model": "knowledge-base", "stream": true, "stream_options": {"include_usage": true},
 "messages": [{"role": "user", "content": "How many days of annual leave do I get?"}]}

-> 200 Content-Type: text/event-stream

data: {"id":"chatcmpl-6f1c...","object":"chat.completion.chunk","created":1795740000,"model":"knowledge-base","choices":[{"index":0,"delta":{"role":"assistant","content":""},"finish_reason":null}],"usage":null}

data: {"id":"chatcmpl-6f1c...",...,"choices":[{"index":0,"delta":{"content":"Every employee receives 24 days of leave."},"finish_reason":null}],"usage":null}

data: {"id":"chatcmpl-6f1c...",...,"choices":[{"index":0,"delta":{},"finish_reason":"stop"}],"usage":null}

data: {"id":"chatcmpl-6f1c...",...,"choices":[],"usage":{"prompt_tokens":300,"completion_tokens":30,"total_tokens":330}}

data: [DONE]
```

Перший фрагмент приходить, щойно стартує нативний стрим. Текст приходить лише тоді, коли нативний процес вирішив відповідати. Чому так — пояснює блок 1.

| Що просить завдання | Де це зроблено |
|---|---|
| Перетворити нативні SSE-події на сумісні фрагменти | Блок 1; крок 4 |
| Правильне обрамлення | Блок 1; кроки 4 і 7 (`strict_reply`) |
| Причини завершення | Блок 1; крок 4 |
| Правило usage | Блок 3; кроки 2 і 4 |
| Помилки | Блок 2; кроки 4 і 5 |
| Скасування | Блок 4; кроки 4, 5 і 7 |
| Суворий тестовий клієнт відновлює ту саму Answer, що й нативний стрим | Крок 7 |
| Поведінка при повторі чи скасуванні описана явно | Блоки 2 і 4; крок 10 |
| Пояснити, що спростувало б цей дизайн | Крок 8 і питання для роздумів |

Терміни, без яких цей урок не обійдеться:

- **Server-Sent Events (SSE):** спосіб надіслати багато маленьких повідомлень однією HTTP-відповіддю. Кожне повідомлення — кілька текстових рядків, а в кінці порожній рядок. Нативний стрим використовує рядки `id:`, `event:` і `data:`; стрим OpenAI — лише рядки `data:`.
- **Фрагмент (chunk):** одне стримінгове повідомлення OpenAI, об'єкт `chat.completion.chunk`. Він несе **дельту** (delta): шматок, який треба додати до того, що клієнт уже показує, наприклад `{"content": "Every employee"}`.
- **Причина завершення (finish reason):** поле, яке каже, що відповідь закінчилася, і чому. Цей сервіс завжди пише `stop`, тобто «відповідь закінчилася нормально».
- **`[DONE]`:** останнє повідомлення повного стриму OpenAI, `data: [DONE]`. Стрим, що закінчився без нього, обірвався.
- **Заголовки надіслано (headers sent):** момент, коли HTTP-статус і заголовки пішли із сервера. Після цього статус, тут 200, змінити вже не можна.
- **Притриманий текст (held text):** текст Answer, який адаптер уже прочитав із нативного стриму, але ще не надіслав, бо нативний процес ще не вирішив, чи його залишати.

## Перш ніж почати

Цей розділ пояснює кожне рішення, на яке спирається код уроку. Кожен блок показує реальну ситуацію в цьому проєкті, що пішло б не так без цього рішення, факт, що лежить в основі, і виправлення. Прочитайте його спершу: кроки на нього спираються.

### 1. Текст притримуємо, доки нативний стрим не вирішить

Нативний стрим надсилає текст моделі в міру надходження, а наприкінці вирішує, чи клієнт може його залишити. OpenAI-клієнт не вміє забрати текст назад. Тож адаптер мусить дочекатися рішення, перш ніж надіслати хоч якийсь текст.

**Ситуація.** Користувач питає «How many days of annual leave do I get?». Пошук знаходить положення про відпустки. Модель пише «You get 99 days and a car.» Потім перевірка підтримки бачить, що жоден доказ (Evidence) не підтримує це речення. Політика утримується від відповіді з причиною `unsupported`. Для нативного стриму цей випадок уже покриває тест `test_an_unsupported_answer_is_withdrawn_and_sends_no_citation`.

**Що відбувається, момент за моментом**, якби адаптер пересилав кожен нативний `text_delta` як фрагмент OpenAI:

| Момент | Нативний сервер надсилає | Нативний клієнт показує | OpenAI-клієнт показав би |
|---|---|---|---|
| 1 | `metadata` | поки нічого | поки нічого |
| 2 | `text_delta` "You get 99 d" | "You get 99 d" | "You get 99 d" |
| 3 | `text_delta` "ays and a car." | "You get 99 days and a car." | "You get 99 days and a car." |
| 4 | `checking` | те саме | те саме |
| 5 | `usage`, потім `completion` з `abstain`, `unsupported` | **лише** фіксоване повідомлення: "I could not verify an answer against the documents." | "You get 99 days and a car.", а після нього фіксоване повідомлення |

**Прихований факт.** Два протоколи по-різному розуміють надісланий текст. У нативному протоколі текст — це чернетка. `completion`, що утримується, або `error` **замінює** її фіксованим повідомленням (див. `StreamedAnswer` в `answering/events.py`). У протоколі OpenAI кожна дельта остаточна. Клієнт лише **дописує**, і жодне повідомлення не може прибрати текст, який він уже показав. До того ж Open WebUI зберігає показане в історію чату.

**Наскільки це погано.** Без притримування користувач прочитає твердження, яке політика відкинула. Те саме твердження залишиться в історії його чату, а повідомлення про утримання виглядатиме як дивна примітка. Це руйнує весь сенс політики утримання (M06). Також це порушує правило приймання завдання: суворий клієнт відновив би іншу Answer, ніж нативний.

**Виправлення.** Адаптер читає нативні події, але не надсилає тексту до термінальної події (`completion` або `error`). Тоді він надсилає те, що залишає нативний клієнт, одним фрагментом із вмістом:

```python
# Was (the obvious translation): text goes on as it comes
if event.name is EventName.TEXT_DELTA:
    yield chunk({"content": event.data.text})

# Became: read everything, send only what the native client keeps
answer = reader.close()          # the native client's final view
yield chunk({"content": reply_content(answer)})   # text, or the fixed message
```

| Що змінюється для OpenAI-клієнта | Що залишається тим самим |
|---|---|
| Поки модель пише, текст не з'являється | Перший фрагмент (роль) приходить одразу |
| Увесь текст приходить одним фрагментом наприкінці | Остаточний текст дорівнює тексту нативного клієнта |
| Відкинута чернетка ніколи не показується | Утримання показує те саме фіксоване повідомлення, що й нативно |

Ціна реальна: користувач не бачить, як відповідь «друкується». Через нативний API він це досі бачить. Нативний дедлайн — 30 секунд (`timeout_seconds` в `openai_answering.py`), тож очікування обмежене.

**Аналогія.** Пряме телеінтерв'ю із семисекундною затримкою: продюсер чує все першим і може вирізати речення, перш ніж воно вийде в ефір. Нативний клієнт — це продюсер; OpenAI-клієнт — глядач, який бачить лише те, що пропустили.

### 2. До заголовків і після заголовків: два види збоїв

Збій може статися до того, як адаптер почав відповідь, або після. До цього це ще звичайна HTTP-помилка. Після цього статус 200 уже пішов, тож про збій доводиться повідомляти всередині стриму.

**Ситуація.** Два збої під час стримінгового запиту:

| Збій | Коли стається | Статус уже надіслано? | Що отримує клієнт |
|---|---|---|---|
| Пошук недоступний (`ConnectionError`) | всередині `AnswerStreamer.open`, до першого байта | ні | HTTP 503 у форматі помилки OpenAI, як у T05 |
| Модель обмежила частоту (`ChatModelRateLimited`) посередині | всередині нативного стриму, після `metadata` | так, 200 | одна подія `data: {"error": {...}}` і жодного `[DONE]` |

**Прихований факт.** HTTP-відповідь починається з рядка статусу, і сервер надсилає його до першого байта тіла. `EventStreamResponse` надсилає `200`, щойно починає перебирати події. Відтоді повідомити про збій можна лише в тілі. Python-клієнт OpenAI перевіряє кожен рядок `data:`. Коли в JSON є ключ `error`, він підіймає `openai.APIError` з `code` цієї помилки.

**Наскільки це було б погано інакше.** Якби адаптер надсилав `[DONE]` після помилки, клієнт, що ігнорує об'єкти `error`, вирішив би, що стрим нормально закінчився з порожнім текстом. Якби він не надсилав нічого, клієнт побачив би стрим, який просто зупинився. Із подією помилки й без `[DONE]` будь-який клієнт зрозуміє, що стрим зазнав збою.

**Виправлення.** Нативний код помилки стає тілом помилки OpenAI, з тим самим кодом і повідомленням, що й HTTP-помилка в T05:

```python
# Was (T05, non-stream): the whole native stream is read first, so a late failure is still HTTP
if answer.outcome is StreamOutcome.FAILED:
    return compatible_refusal(answer_failure_refusal(answer), request)

# Became (stream): the status is out, so the failure is the last event, with no [DONE]
if answer is None or answer.outcome is StreamOutcome.FAILED:
    yield _data(self._failed(answer))
```

Текст, притриманий до помилки, ніколи не надсилається, тож клієнт ніколи не бачить половини відповіді. Зламаний нативний стрим (той, що закінчився без термінальної події або порушив свої правила) повідомляється як `internal_error`.

### 3. Usage — лише на прохання

OpenAI надсилає використання токенів (usage) у стримі, лише коли запит містить `"stream_options": {"include_usage": true}`. Тоді перед `[DONE]` приходить ще один фрагмент: з порожнім списком `choices` і об'єктом `usage`. Усі інші фрагменти несуть `"usage": null`.

Адаптер дотримується того самого правила. `stream_options` може містити лише `include_usage`; будь-яка інша опція — це `unsupported_parameter`. Як і в OpenAI, `stream_options` без `stream: true` дає 400 (`invalid_request`, параметр `stream_options`). Утримання, коли модель не викликали, повідомляє нулі, як і completion у T05.

### 4. Скасування й власний запис адаптера (знахідка рев'ю)

Коли клієнт іде, нативний стрим треба закрити, щоб модель зупинилася. Змагальне рев'ю знайшло, що нативний запис тоді може казати `completed`, хоча клієнт не отримав тексту. Тепер адаптер веде власний запис про те, чи клієнт справді отримав кінець.

**Закриття.** `EventStreamResponse` уже стежить, чи клієнт не пішов, і тоді викликає `aclose()` на тілі, яке стримить. `ChatChunkStream.aclose()` адаптера закриває свої фрагменти, а потім нативний `AnswerStream`. Це закриває стрим моделі, і нативний запис завершується як `cancelled`. Якщо клієнт іде ще до відкриття нативного стриму, маршрут відповідає 499, як у T05.

**Ситуація, яку знайшло рев'ю.** Повільний клієнт просить стрим, і відповідь готова:

| Момент | Адаптер | Нативний стрим | Клієнт |
|---|---|---|---|
| 1 | надсилає фрагмент ролі | надіслав `metadata` | має фрагмент ролі |
| 2 | читає текст, притримує його | надсилає `text_delta`, `citation`, `usage` | нічого нового |
| 3 | читає `completion` | ставить у запис `completed`, чекає на `yield completion` | нічого нового |
| 4 | пише фрагмент із вмістом; запис зависає | чекає | повільний, потім іде |
| 5 | його закриває `EventStreamResponse` | його закрито; запис каже **`completed`, `answered`, текст `kept`** | отримав лише фрагмент ролі |

**Прихований факт.** Асинхронний генератор зупиняється на кожному `yield`, доки споживач не попросить наступний елемент. Тож код одразу **після** `yield` виконується лише тоді, коли споживач забрав цей елемент і повернувся. Нативний стрим ставить `completed` **перед** `yield completion`, і це навмисно. Нативний тест `test_a_client_that_read_the_terminal_event_and_left_is_not_cancelled` (у `tests/test_stream_failures.py`) каже: читач, що забрав термінальну подію, отримав увесь стрим. Для нативного клієнта цей читач — сам клієнт. Через адаптер цей читач — адаптер, а текст ще треба записати.

**Наскільки це погано.** Відповідь користувача й подія аудиту в порядку: аудит, за задумом, записує рішення ще до надсилання Citation. Помиляється лише журнал оператора: він каже, що користувач отримав відповідь, хоча це не так. Це важливо, коли хтось розслідує скаргу «я так і не отримав відповіді».

**Виправлення.** Нативний контракт залишаємо як є, бо попередній урок закріпив його тестом. Натомість адаптер пише власний запис, "chat stream ended", і ставить результат лише **після** свого останнього `yield`:

```python
# Was: no record of what the client received
yield DONE

# Became: set after the yield, so it runs only once [DONE] was taken
yield DONE
outcome = "completed"
# ... and in `finally`: self._end(outcome)   -> "completed", "failed", or "cancelled"
```

| Подія | Нативний запис | Запис адаптера |
|---|---|---|
| Клієнт читає все до `[DONE]` | `completed` | `completed` |
| Клієнт іде, поки пишеться притриманий текст | `completed` | `cancelled` |
| Модель зазнає збою, подію помилки записано | `failed` | `failed` |
| Клієнт іде, поки пише модель | `cancelled` | `cancelled` |

**Аналогія.** Сторінка відстеження кур'єра пише «передано на доставку», коли посилка виїжджає зі складу. Для складу це правда, але лише сканування біля дверей каже, що клієнт її отримав. Запис адаптера — це сканування біля дверей.

### Інші знахідки рев'ю

- **Текст, схожий на обрамлення.** Відповідь із розривом рядка, `data: [DONE]`, `\r\n` чи U+2028 теоретично могла б завершити подію раніше або підробити `[DONE]`. Але не може: фрагмент — це JSON, а JSON записує кожен розрив рядка як два символи `\n`. Це перевіряють тест Hypothesis і тест із фіксованим ворожим текстом.
- **Закриття з іншої задачі.** Виклик `aclose()`, поки інша задача всередині `anext()`, підіймає `RuntimeError: aclose(): asynchronous generator is already running`. `EventStreamResponse` закриває лише після того, як його задача запису завершилася, тож у застосунку цього статися не може. Не діліть один `ChatChunkStream` між задачами.

### Відомі обмеження

- Поки текст притримано, жоден байт не надсилається. Проксі, що обриває простійні з'єднання швидше за 30-секундний нативний дедлайн, може обірвати стрим. Значення nginx за замовчуванням — 60 секунд. SSE-коментарі (`: keep-alive`) на кожен притриманий `text_delta` це виправили б; тут їх не додано.
- Через адаптер відповідь не з'являється «в міру друку». Нативний API досі стримить текст наживо.
- Citation поки не входять у фрагменти. Їх додасть M09-T07.
- Уточнювальне питання досі обробляється як окреме Question, як у T05.
- Жодна робоча точка входу поки не збирає застосунок, тож маршрут працює лише в тестах, доки корінь композиції не підключить `AnswerStreamer`.

## Крок 1 — Прочитати, передбачити й побачити, як перевірка падає

У цьому кроці програмувати не треба.

Цей крок змушує вас записати передбачення до появи коду, щоб пізніші результати щось означали. Прочитайте:

- `src/knowledge_service/answering/events.py`: docstring модуля, `AnswerEventReader.feed` і `close`, а також `StreamedAnswer`.
- `src/knowledge_service/app.py`: `EventStreamResponse` і маршрут `create_chat_completion`.
- `src/knowledge_service/answering/streaming.py`: `AnswerStream` і рядки навколо `yield completion`.

Запишіть у робочий журнал три передбачення:

1. Що маршрут із T05 відповідає сьогодні на `"stream": true`: статус, `code` і `param`.
2. У нативному стримі для «You get 99 days and a car.»: які події несуть текст і яка подія каже клієнту його викинути.
3. Коли `EventStreamResponse` закриває тіло, яке стримить, який метод він викликає і що цей метод має закрити, щоб модель зупинилася?

Потім запустіть:

```bash
uv run pytest tests/test_compatible_chat_stream.py -q
```

Перевірка: pytest друкує `ERROR: file or directory not found: tests/test_compatible_chat_stream.py` і `no tests ran`, код виходу 4. Запишіть результат у журнал.

## Крок 2 — Приймати `stream` і `stream_options` у перекладі чату

Крок із програмуванням.

**Простими словами:** перевірка запиту вчиться приймати стримінговий запит і його єдину опцію — чи надсилати usage наприкінці. Також вона виносить три невеликі шматки коду T05, що будують відповідь, щоб стримінговий код міг їх використати: ID completion, текст, який показує клієнт, і кількість токенів. Після цього шлях без стриму працює точно як раніше, а шлях зі стримом має з цього файлу все потрібне.

| Зміна | Що вона робить |
|---|---|
| `StreamOptions` | Приймає лише `include_usage`, зі строгими типами; будь-яка інша опція — `unsupported_parameter` |
| `ChatRequest.stream_options` | Нове поле |
| `question_of` | Більше не відхиляє `stream: true`; відхиляє `stream_options` без `stream: true` |
| `completion_id`, `reply_content`, `chat_usage` | Винесені з `chat_completion`, щоб обидва шляхи будували однакові значення |

У `src/knowledge_service/compatibility/chat.py` оновіть перший пункт docstring модуля:

```python
- **Only what it can honour.** A request names the configured model and
  sends `messages`, and at most `stream`, `stream_options` with
  `include_usage`, and `n: 1` besides. Any other parameter, such as
  `temperature`, `max_tokens`, or `tools`, is refused with
  `unsupported_parameter` and its name, never ignored: the native
  workflow has fixed generation settings and a fixed answer format.
```

Додайте імпорт поруч з імпортом `typing`:

```python
from uuid import UUID
```

Додайте `StreamOptions` над `ChatRequest`, а нове поле — в `ChatRequest`:

```python
class StreamOptions(BaseModel):
    """How to stream: only whether the usage comes as a last chunk."""

    model_config = ConfigDict(extra="forbid", strict=True)

    include_usage: bool | None = None


class ChatRequest(BaseModel):
    """The parameters of `POST /chat/completions` this adapter reads."""

    model_config = ConfigDict(extra="forbid", strict=True)

    model: str
    messages: list[ChatMessage] = Field(min_length=1, max_length=MAX_CHAT_MESSAGES)
    stream: bool | None = None
    stream_options: StreamOptions | None = None
    n: int | None = None
```

У `question_of` замініть блок `if request.stream:` (той, що відхиляв стрим) на:

```python
    if request.stream_options is not None and not request.stream:
        # As OpenAI answers it: the options of a stream need a stream.
        raise ChatRefusal(
            400,
            "invalid_request",
            "Stream options are only allowed when streaming",
            "stream_options",
        )
```

Замініть тіло `chat_completion` після його docstring і додайте під ним три помічники:

```python
    return ChatCompletion(
        id=completion_id(answer.request_id),
        created=created,
        model=model.model_id,
        choices=[ChatChoice(message=AssistantMessage(content=reply_content(answer)))],
        usage=chat_usage(answer),
    )


def completion_id(request_id: UUID) -> str:
    """The completion's ID: the request's, so logs and replies match."""
    return f"chatcmpl-{request_id.hex}"


def reply_content(answer: StreamedAnswer) -> str:
    """What the client shows: the Answer's text, or the abstention's message."""
    if answer.outcome is StreamOutcome.ANSWERED:
        return answer.text
    if answer.outcome is StreamOutcome.ABSTAINED and answer.message is not None:
        return answer.message
    raise ValueError("only an answered or abstained Answer has a completion")


def chat_usage(answer: StreamedAnswer) -> ChatUsage:
    """The tokens billed for the Answer; zero when no model was asked."""
    usage = answer.usage
    return ChatUsage(
        prompt_tokens=0 if usage is None else usage.input_tokens,
        completion_tokens=0 if usage is None else usage.output_tokens,
        total_tokens=0 if usage is None else usage.total_tokens,
    )
```

Тут важливе `strict=True`: без нього Pydantic перетворив би `"include_usage": "yes"` на `True`. З ним неправильний тип дає 400.

Перевірка: `uv run pytest tests/test_compatible_chat.py -q` дає `2 failed, 62 passed`. Два падіння — це випадки з T05, які чекають, що `stream: true` і `stream_options` відхиляються; крок 6 їх прибирає.

## Крок 3 — Будувати тіло помилки OpenAI без відповіді

Крок із програмуванням.

**Простими словами:** зараз адаптер уміє будувати помилку OpenAI лише як цілу HTTP-відповідь. Помилка стриму — не відповідь, а одна подія всередині стриму, тож тіло помилки треба вміти будувати окремо. Цей крок виносить тіло в окрему функцію, а наявна функція працює далі, викликаючи її.

У `src/knowledge_service/compatibility/models.py` замініть `compatible_error` на ці дві функції:

```python
def compatible_error_body(
    *, status_code: int, code: str, message: str, param: str | None = None
) -> CompatibleError:
    """OpenAI's error body for a status, with the native code and message."""
    return CompatibleError(
        error=CompatibleErrorDetail(
            message=message,
            type=_ERROR_TYPES.get(status_code, "server_error"),
            param=param,
            code=code,
        )
    )


def compatible_error(
    *,
    status_code: int,
    code: str,
    message: str,
    headers: dict[str, str] | None = None,
    param: str | None = None,
) -> JSONResponse:
    """An error response in OpenAI's shape, with the native code and message."""
    body = compatible_error_body(
        status_code=status_code, code=code, message=message, param=param
    )
    return JSONResponse(
        status_code=status_code,
        content=body.model_dump(mode="json"),
        headers=headers,
    )
```

Статус і далі визначає `type` помилки: 429 — це `rate_limit_error` і в HTTP-помилці, і в події стриму.

Перевірка: `uv run pytest tests/test_compatible_models.py -q` проходить, як і раніше.

## Крок 4 — Написати переклад стриму

Крок із програмуванням.

**Простими словами:** цей новий файл і є стримінговий адаптер. Він читає нативні події одну за одною. Фрагмент ролі він надсилає, щойно стартує нативний стрим, а все інше притримує, доки нативний стрим не скаже, чим закінчиться. Тоді він надсилає те, що залишив би нативний клієнт, маркер кінця і, якщо просили, usage. Збій натомість стає подією помилки. Закриття адаптера закриває нативний стрим, а сам адаптер записує в журнал, чи клієнт справді отримав кінець.

| Частина | Що вона містить або робить |
|---|---|
| `ChunkChoice`, `ChatCompletionChunk` | Форма фрагмента OpenAI; `delta` — простий словник, тож фрагменти ролі, вмісту й завершення містять лише свої ключі |
| `ChatChunkStream.__init__` | Зберігає нативний стрим і значення, які повторює кожен фрагмент; створює генератор, але не запускає його |
| `headers_sent` | Передає виклик далі, щоб нативний запис знав, що заголовки пішли (його викликає `EventStreamResponse`) |
| `aclose` | Закриває фрагменти, потім нативний стрим, потім гарантує, що запис існує |
| `_translated` | Сам переклад: фрагмент ролі на `metadata`, притримування, потім вміст, завершення, usage, `[DONE]`; або одна подія помилки |
| `_end` | Один раз пише в журнал "chat stream ended" з ID completion і результатом, ніколи не текст |
| `_data` | Одна SSE-подія: `data: <JSON>` і порожній рядок |

Три деталі легко пропустити:

- `reader.feed` повертає лише події, які завершив цей блок байтів, а `reader.close()` перевіряє, що стрим закінчився правильно. Нативний стрим без термінальної події падає саме там і стає `internal_error`.
- `except Exception` не ловить `GeneratorExit` чи `CancelledError`, бо це `BaseException`. Тож клієнт, що пішов, ніколи не перетворюється на подію помилки.
- `outcome = "completed"` стоїть **після** `yield DONE`, з причини з блоку 4. Якщо підняти його на рядок вище, тест падає (крок 8).

Створіть `src/knowledge_service/compatibility/chat_stream.py`:

```python
"""Streamed chat completions: the native events, told as OpenAI's chunks.

An OpenAI client that sends `stream: true` reads Server-Sent Events of
OpenAI's kind: each event is one `data:` line holding a
`chat.completion.chunk`, and the stream ends with `data: [DONE]`. This
module reads the native event stream (`answering.events`) and writes those
chunks.

What the translation promises:

- **The Answer a native client keeps.** A native client replaces the
  streamed text when the stream abstains or fails; an OpenAI client can
  only add to it. So the text is held until the native stream decides,
  and only then sent: the Answer's text, or the abstention's fixed
  message. Text a native client would throw away never reaches an OpenAI
  client.
- **One framing.** First a chunk with the assistant's role, as soon as
  the native stream starts; then the content; then an empty chunk with
  `finish_reason: "stop"`; then, only when `include_usage` asked for it,
  a chunk with no choices and the billed usage; then `data: [DONE]`.
  Every chunk has the same ID, creation time, and model.
- **A failure is an `error` event.** Once the headers are out, the status
  stays 200, so a failure ends the stream with OpenAI's error body,
  `data: {"error": {...}}`, and no `[DONE]`. OpenAI's client raises it as
  an `APIError`, and a stream without `[DONE]` is never complete.
- **Closed with the native stream.** Closing the chunks closes the native
  events, so the model stops and the record ends as `cancelled`.
- **Its own record of delivery.** The native record ends `completed` once
  the adapter has read the decision, before the held text is written. So
  the adapter logs "chat stream ended" too: `completed` only when the
  client asked for more after `[DONE]`, `failed` after the error event,
  `cancelled` otherwise, with the completion ID and never text.
- **Quiet.** A broken native stream is logged by its type alone.
"""

import logging
from collections.abc import AsyncGenerator, Callable
from typing import Final, Literal

from pydantic import BaseModel

from knowledge_service.answering.events import (
    AnswerEventReader,
    EventName,
    StreamedAnswer,
    StreamOutcome,
)
from knowledge_service.answering.streaming import AnswerStream
from knowledge_service.compatibility.chat import ChatUsage, chat_usage, reply_content
from knowledge_service.compatibility.models import CompatibleError, CompatibleModel

logger = logging.getLogger(__name__)

# The last event of a complete stream.
DONE: Final = b"data: [DONE]\n\n"


class ChunkChoice(BaseModel):
    """The one choice of a chunk: what to add, and whether it is done."""

    index: Literal[0] = 0
    delta: dict[str, str]
    finish_reason: Literal["stop"] | None = None


class ChatCompletionChunk(BaseModel):
    """OpenAI's `chat.completion.chunk`: one piece of a streamed completion."""

    id: str
    object: Literal["chat.completion.chunk"] = "chat.completion.chunk"
    created: int
    model: str
    choices: list[ChunkChoice]
    usage: ChatUsage | None = None


class ChatChunkStream:
    """The chunks of one streamed completion, read from a native stream.

    Iterate it once, as `EventStreamResponse` does. Closing it closes the
    native stream, also when no chunk was asked for.
    """

    def __init__(
        self,
        events: AnswerStream,
        *,
        completion_id: str,
        model: CompatibleModel,
        created: int,
        include_usage: bool,
        failed: Callable[[StreamedAnswer | None], CompatibleError],
    ) -> None:
        self._events = events
        self._id = completion_id
        self._model = model.model_id
        self._created = created
        self._include_usage = include_usage
        self._failed = failed
        self._ended = False
        self._chunks = self._translated()

    def __aiter__(self) -> ChatChunkStream:
        return self

    def headers_sent(self) -> None:
        """Tell the native stream the headers are out, for its record."""
        self._events.headers_sent()

    async def __anext__(self) -> bytes:
        return await anext(self._chunks)

    async def aclose(self) -> None:
        try:
            await self._chunks.aclose()
        finally:
            try:
                await self._events.aclose()
            finally:
                # Closed before its first chunk, the generator never ran.
                self._end("cancelled")

    async def _translated(self) -> AsyncGenerator[bytes]:
        # Set only once the consumer asks for more after the last chunk:
        # only then was it written.
        outcome = "cancelled"
        try:
            reader = AnswerEventReader()
            answer: StreamedAnswer | None = None
            try:
                async for block in self._events:
                    for event in reader.feed(block):
                        if event.name is EventName.METADATA:
                            yield self._chunk({"role": "assistant", "content": ""})
                answer = reader.close()
            except Exception as error:
                # The native stream always ends with a terminal event; one
                # that does not, or that breaks its rules, is the server's.
                logger.error("native answer stream unusable: %s", type(error).__name__)
            if answer is None or answer.outcome is StreamOutcome.FAILED:
                yield _data(self._failed(answer))
                outcome = "failed"
                return
            yield self._chunk({"content": reply_content(answer)})
            yield self._chunk({}, finish_reason="stop")
            if self._include_usage:
                yield _data(self._completion_chunk([], usage=chat_usage(answer)))
            yield DONE
            outcome = "completed"
        finally:
            self._end(outcome)

    def _end(self, outcome: str) -> None:
        """Log how the client's stream ended, once."""
        if self._ended:
            return
        self._ended = True
        logger.info(
            "chat stream ended",
            extra={"chat_stream": {"completion_id": self._id, "outcome": outcome}},
        )

    def _chunk(
        self, delta: dict[str, str], finish_reason: Literal["stop"] | None = None
    ) -> bytes:
        choice = ChunkChoice(delta=delta, finish_reason=finish_reason)
        return _data(self._completion_chunk([choice]))

    def _completion_chunk(
        self, choices: list[ChunkChoice], usage: ChatUsage | None = None
    ) -> ChatCompletionChunk:
        return ChatCompletionChunk(
            id=self._id,
            created=self._created,
            model=self._model,
            choices=choices,
            usage=usage,
        )


def _data(body: BaseModel) -> bytes:
    """One SSE event: a `data:` line and a blank line.

    JSON escapes every line break, so no text can end the event early.
    """
    return f"data: {body.model_dump_json()}\n\n".encode()
```

Перевірка: `uv run pyright src/knowledge_service/compatibility` показує `0 errors`.

## Крок 5 — Направити `stream: true` до перекладу

Крок із програмуванням.

**Простими словами:** маршрут чату тепер дивиться на `stream`. Без нього нічого не змінюється. З ним маршрут відкриває нативний стрим точно так, як це робить нативний маршрут питань. Тож збої до першого байта, як і раніше, є HTTP-помилками, а клієнт, що пішов рано, отримує 499. Потім маршрут передає нативний стрим новому перекладу й повертає його як SSE-відповідь.

У `src/knowledge_service/app.py` розширте два імпорти сумісності:

```python
from knowledge_service.compatibility.chat import (
    MAX_CHAT_BODY_BYTES,
    ChatCompletion,
    ChatRefusal,
    chat_completion,
    chat_request,
    completion_id,
    question_of,
)
from knowledge_service.compatibility.chat_stream import ChatChunkStream
from knowledge_service.compatibility.models import (
    CompatibleError,
    CompatibleModel,
    ModelList,
    compatible_error,
    compatible_error_body,
    model_list,
)
```

Після `answer_failure_refusal` додайте функцію, що перетворює стрим зі збоєм на тіло помилки OpenAI. Вона повторно використовує відображення з T05, тож код і повідомлення збігаються з помилкою без стриму:

```python
def chat_stream_error(answer: StreamedAnswer | None) -> CompatibleError:
    """The `error` event that ends a chat stream; None is a broken stream."""
    refusal = (
        failure_refusal(FailureKind.INTERNAL)
        if answer is None
        else answer_failure_refusal(answer)
    )
    return compatible_error_body(
        status_code=refusal.status_code, code=refusal.code, message=refusal.message
    )
```

Перед `request_id_from` додайте спільні SSE-заголовки, щоб обидва стримінгові маршрути надсилали однакові:

```python
def event_stream_headers(request_id: UUID) -> dict[str, str]:
    """No cache and no proxy buffering, so each event leaves at once."""
    return {
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",
        "X-Request-ID": str(request_id),
    }
```

У `create_chat_completion` збережіть розібраний запит, бо маршруту тепер потрібні `stream` і `stream_options`:

```python
            body = await read_bytes(request, MAX_CHAT_BODY_BYTES)
            chat = chat_request(body)
            question = question_of(chat, offered_model)
```

Одразу після `answering = streamer` і перед `async def answered()` додайте гілку стриму:

```python
        if chat.stream:
            try:
                events = await _unless_client_leaves(
                    request,
                    answering.open(
                        question, reader=caller.reader, request_id=request_id
                    ),
                    AnswerStream.aclose,
                )
            except asyncio.CancelledError:
                raise
            except Exception as error:
                # Nothing was sent yet, so a failure is still a plain HTTP error.
                logger.error("chat completion failed: %s", type(error).__name__)
                return compatible_refusal(
                    failure_refusal(classify_failure(error)), request
                )
            if events is None:
                # Nobody is left to read it; 499 marks the request in access logs.
                return Response(status_code=499)
            options = chat.stream_options
            chunks = ChatChunkStream(
                events,
                completion_id=completion_id(request_id),
                model=offered_model,
                created=int(time.time()),
                include_usage=options is not None and options.include_usage is True,
                failed=chat_stream_error,
            )
            return EventStreamResponse(chunks, headers=event_stream_headers(request_id))
```

`AnswerStream.aclose` передається як `discard`: якщо нативний стрим відкривається саме тоді, коли клієнт іде, `_unless_client_leaves` закриває його, тож його запис однаково завершується. `include_usage is True` трактує `null` і `false` однаково.

Насамкінець, наприкінці `ask_question`, використайте спільні заголовки:

```python
        return EventStreamResponse(events, headers=event_stream_headers(request_id))
```

Перевірка: `uv run pyright src` показує `0 errors`.

## Крок 6 — Оновити тести відмов із T05

Крок із програмуванням.

**Простими словами:** два випадки тестів із T05 кажуть, що `stream: true` і `stream_options` відхиляються. Це вже неправда, тож вони йдуть. Їхню нову поведінку перевіряє крок 7.

У `tests/test_compatible_chat.py`, у списку параметрів `test_a_parameter_it_cannot_honour_is_refused_by_name`, видаліть ці два рядки:

```python
        ({"stream_options": {"include_usage": True}}, "stream_options"),
        ({"stream": True}, "stream"),
```

Перевірка: `uv run pytest tests/test_compatible_chat.py -q` дає `62 passed`.

## Крок 7 — Написати суворого клієнта й тести стриму

Крок із програмуванням.

**Простими словами:** ці тести читають стрим так, як читав би прискіпливий клієнт, і порівнюють результат із тим, що нативний клієнт отримує з того самого нативного стриму. Перша група подає написані вручну нативні стрими прямо в переклад, включно з випадковим і ворожим текстом. Друга група йде через справжній маршрут зі справжнім нативним процесом і власним клієнтом OpenAI. Остання група перевіряє запис адаптера про доставку.

| Помічник або група | Що робить |
|---|---|
| `strict_reply` | Приймає лише задокументоване обрамлення: один рядок `data:` на подію; той самий ID, час і модель у кожному фрагменті; спершу фрагмент ролі; вміст лише у фрагментах вмісту; один `stop`; фрагмент usage останнім; потім `[DONE]`, або помилка й жодного `[DONE]`. Повертає відновлений текст, причину завершення, usage і помилку |
| `NativeEvents`, `translated`, `native` | Нативний стрим із фіксованих блоків (їх пише справжній `AnswerEventWriter`), байти адаптера для нього і те, що бачить у ньому нативний клієнт |
| Тести Hypothesis | Будь-який текст відновлюється точно; `MARKER`, надісланий перед утриманням, ніколи не з'являється в байтах |
| Тести маршруту | Клієнт OpenAI стримить Answer; відкликана Answer надсилає лише повідомлення; збій посеред стриму — подія помилки, яку SDK підіймає; перевірки опцій; клієнт, що пішов посеред відповіді, закриває модель; 499 до стриму |
| Тести запису | "chat stream ended" каже `completed`, `failed` або `cancelled`, включно з повільним клієнтом із блоку 4 |

Тести повторно використовують підробки з попередніх уроків: `answer_stream`, `CITATIONS`, `UNSUPPORTED` з `test_answer_events.py`; `app_with`, `post`, `sdk`, `raw_scope` з `test_compatible_chat.py`; `streamer`, `reply_json`, `READER` з `test_streaming.py`.

Створіть `tests/test_compatible_chat_stream.py`:

```python
"""Streamed chat completions, read by a strict client and by OpenAI's own.

`strict_reply` reads the bytes as the protocol allows them and nothing
else: one `data:` line per event, chunks of one completion in order, and
`[DONE]` or an error at the end. Every test compares what it rebuilds with
what a native client rebuilds from the same native stream.
"""

import asyncio
import json
import logging
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import openai
import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from evidence_fakes import MARKER
from knowledge_service.answering.abstention import AbstentionReason, EvidenceSignals
from knowledge_service.answering.events import (
    AnswerEventReader,
    AnswerEventWriter,
    StreamedAnswer,
    StreamOutcome,
)
from knowledge_service.answering.evidence import build_evidence
from knowledge_service.answering.prompt import has_visible_text
from knowledge_service.answering.streaming import FoundEvidence
from knowledge_service.app import chat_stream_error
from knowledge_service.compatibility.chat import completion_id, reply_content
from knowledge_service.compatibility.chat_stream import ChatChunkStream
from knowledge_service.compatibility.models import CompatibleModel
from knowledge_service.errors import FailureKind
from knowledge_service.language import Language
from knowledge_service.model import ChatModelRateLimited
from test_answer_events import (
    ANSWER as ANSWERED,
)
from test_answer_events import (
    CITATIONS,
    UNSUPPORTED,
    answer_stream,
)
from test_answer_events import (
    REQUEST_ID as NATIVE_REQUEST_ID,
)
from test_answer_events import (
    USAGE as NATIVE_USAGE,
)
from test_compatible_chat import (
    ASK,
    REQUEST_ID,
    Asked,
    Recording,
    app_with,
    error_of,
    post,
    raw_scope,
    sdk,
)
from test_streaming import ANSWER, QUESTION, READER, USAGE, reply_json, streamer

CREATED = 1_800_000_000
STREAM = {**ASK, "stream": True}
WITH_USAGE = {**STREAM, "stream_options": {"include_usage": True}}


# --- A strict client -----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class StrictReply:
    """What a strict client rebuilt from the bytes of one stream."""

    completion_id: str | None
    content: str
    finish_reason: str | None
    usage: dict[str, Any] | None
    error: dict[str, Any] | None
    done: bool


def _no_constant(name: str) -> object:
    raise AssertionError(f"not JSON: {name}")


def strict_reply(raw: bytes) -> StrictReply:
    """The reply in `raw`, after checking every rule of the framing."""
    text = raw.decode("utf-8")
    assert "\r" not in text
    assert text.endswith("\n\n")
    payloads: list[str] = []
    for event in text[:-2].split("\n\n"):
        # One `data:` line per event: JSON escapes every line break.
        assert "\n" not in event
        assert event.startswith("data: ")
        payloads.append(event.removeprefix("data: "))
    done = payloads[-1] == "[DONE]"
    if done:
        payloads.pop()
    assert "[DONE]" not in payloads
    bodies: list[dict[str, Any]] = [
        json.loads(payload, parse_constant=_no_constant) for payload in payloads
    ]
    error: dict[str, Any] | None = None
    if bodies and "error" in bodies[-1]:
        last = bodies.pop()
        assert list(last) == ["error"]
        assert not done
        detail: dict[str, Any] = last["error"]
        assert set(detail) == {"message", "type", "param", "code"}
        error = detail
    assert done or error is not None
    # The first chunk names the role, before any content.
    first = bodies[0]
    assert first["choices"] == [
        {
            "index": 0,
            "delta": {"role": "assistant", "content": ""},
            "finish_reason": None,
        }
    ]
    content: list[str] = []
    finish_reason: str | None = None
    usage: dict[str, Any] | None = None
    for index, body in enumerate(bodies):
        assert list(body) == ["id", "object", "created", "model", "choices", "usage"]
        assert body["object"] == "chat.completion.chunk"
        assert (body["id"], body["created"], body["model"]) == (
            first["id"],
            first["created"],
            first["model"],
        )
        assert usage is None  # the usage chunk is the last chunk
        if index == 0:
            assert body["usage"] is None
            continue
        if body["choices"] == []:
            assert finish_reason == "stop"
            usage = body["usage"]
            assert usage is not None
            assert set(usage) == {"prompt_tokens", "completion_tokens", "total_tokens"}
            continue
        assert finish_reason is None
        assert body["usage"] is None
        [choice] = body["choices"]
        if choice["finish_reason"] is None:
            assert list(choice) == ["index", "delta", "finish_reason"]
            assert choice["index"] == 0
            assert list(choice["delta"]) == ["content"]
            content.append(choice["delta"]["content"])
        else:
            assert choice == {"index": 0, "delta": {}, "finish_reason": "stop"}
            finish_reason = "stop"
    if done:
        assert finish_reason == "stop"
    return StrictReply(
        completion_id=first["id"],
        content="".join(content),
        finish_reason=finish_reason,
        usage=usage,
        error=error,
        done=done,
    )


# --- The translation, over native streams written by the native writer ----------------


class NativeEvents:
    """A native stream of fixed blocks that records how it was used."""

    def __init__(self, blocks: list[bytes]) -> None:
        self.blocks = list(blocks)
        self.closed = False
        self.headers = False

    def __aiter__(self) -> NativeEvents:
        return self

    async def __anext__(self) -> bytes:
        if not self.blocks:
            raise StopAsyncIteration
        return self.blocks.pop(0)

    def headers_sent(self) -> None:
        self.headers = True

    async def aclose(self) -> None:
        self.closed = True


def chunk_stream(
    events: NativeEvents, *, include_usage: bool = False
) -> ChatChunkStream:
    return ChatChunkStream(
        events,  # type: ignore[arg-type]
        completion_id=completion_id(NATIVE_REQUEST_ID),
        model=CompatibleModel(),
        created=CREATED,
        include_usage=include_usage,
        failed=chat_stream_error,
    )


async def translated(blocks: list[bytes], *, include_usage: bool = False) -> bytes:
    stream = chunk_stream(NativeEvents(blocks), include_usage=include_usage)
    try:
        return b"".join([chunk async for chunk in stream])
    finally:
        await stream.aclose()


def native(blocks: list[bytes]) -> StreamedAnswer:
    reader = AnswerEventReader()
    for block in blocks:
        reader.feed(block)
    return reader.close()


async def test_a_strict_client_rebuilds_the_native_answer() -> None:
    blocks = answer_stream()

    reply = strict_reply(await translated(blocks))

    assert reply.content == native(blocks).text
    assert (reply.finish_reason, reply.done) == ("stop", True)
    assert reply.completion_id == f"chatcmpl-{NATIVE_REQUEST_ID.hex}"
    assert reply.usage is None


@settings(max_examples=200, deadline=None)
@given(st.lists(st.text(min_size=1, max_size=40), min_size=1, max_size=8))
async def test_any_answer_text_is_rebuilt_exactly(deltas: list[str]) -> None:
    # Line breaks, `data:`, `[DONE]`, quotes: whatever the text holds.
    assume(has_visible_text("".join(deltas)))
    blocks = answer_stream(*deltas)

    reply = strict_reply(await translated(blocks))

    assert reply.content == native(blocks).text == "".join(deltas)


async def test_text_that_looks_like_framing_stays_inside_its_chunk() -> None:
    text = 'Ends here.\n\ndata: [DONE]\n\ndata: {"error":{}}\r\n'
    blocks = answer_stream(text)

    raw = await translated(blocks)

    assert strict_reply(raw).content == text
    # Only one `[DONE]` is an event of its own: the text's is escaped JSON.
    assert raw.count(b"\ndata: [DONE]\n") == 1


@settings(max_examples=100, deadline=None)
@given(st.lists(st.text(min_size=1, max_size=40), max_size=5))
async def test_text_a_native_client_replaces_is_never_sent(before: list[str]) -> None:
    writer = AnswerEventWriter(NATIVE_REQUEST_ID)
    blocks = [writer.metadata()]
    blocks += [writer.text_delta(text) for text in [*before, MARKER]]
    blocks += [writer.usage(NATIVE_USAGE)]
    blocks += [writer.completion(UNSUPPORTED, Language.ENGLISH)]

    raw = await translated(blocks)

    assert MARKER.encode() not in raw
    reply = strict_reply(raw)
    assert reply.content == reply_content(native(blocks))
    assert reply.finish_reason == "stop"


async def test_an_error_after_text_sends_no_text_and_no_done() -> None:
    writer = AnswerEventWriter(NATIVE_REQUEST_ID)
    blocks = [
        writer.metadata(),
        writer.text_delta(MARKER),
        writer.citation(CITATIONS[0]),
        writer.usage(NATIVE_USAGE),
        writer.error(FailureKind.DEPENDENCY),
    ]

    raw = await translated(blocks)

    assert MARKER.encode() not in raw
    reply = strict_reply(raw)
    assert (reply.content, reply.done, reply.finish_reason) == ("", False, None)
    assert reply.error == {
        "message": "A required service is unavailable",
        "type": "server_error",
        "param": None,
        "code": "dependency_unavailable",
    }


async def test_a_native_stream_cut_off_ends_in_an_internal_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    blocks = answer_stream(MARKER)[:-1]  # no terminal event

    reply = strict_reply(await translated(blocks))

    assert reply.error is not None
    assert reply.error["code"] == "internal_error"
    assert not reply.done
    assert MARKER not in caplog.text


async def test_a_native_stream_that_breaks_its_rules_ends_in_an_internal_error() -> (
    None
):
    blocks = answer_stream()
    blocks[2], blocks[3] = blocks[3], blocks[2]  # a gap in the event IDs

    reply = strict_reply(await translated(blocks))

    assert reply.error is not None
    assert reply.error["code"] == "internal_error"


async def test_the_usage_chunk_comes_last_only_when_asked_for() -> None:
    blocks = answer_stream()

    asked = strict_reply(await translated(blocks, include_usage=True))
    not_asked = strict_reply(await translated(blocks))

    assert asked.usage == {
        "prompt_tokens": NATIVE_USAGE.input_tokens,
        "completion_tokens": NATIVE_USAGE.output_tokens,
        "total_tokens": NATIVE_USAGE.total_tokens,
    }
    assert not_asked.usage is None


async def test_closing_the_chunks_closes_the_native_stream() -> None:
    events = NativeEvents(answer_stream())
    stream = chunk_stream(events)

    await anext(stream)
    await stream.aclose()

    assert events.closed


async def test_closing_before_any_chunk_still_closes_the_native_stream() -> None:
    events = NativeEvents(answer_stream())

    await chunk_stream(events).aclose()

    assert events.closed


def test_the_headers_reach_the_native_record() -> None:
    events = NativeEvents([])

    chunk_stream(events).headers_sent()

    assert events.headers


def test_the_answer_used_by_the_writer_is_an_answer() -> None:
    # Guards the fixture: `answer_stream` ends with a decision to answer.
    assert native(answer_stream()).outcome is StreamOutcome.ANSWERED
    assert ANSWERED.reason is None


# --- The route, over the real native workflow ---------------------------------------


async def native_answer(**options: Any) -> StreamedAnswer:
    """What a native client rebuilds from the same fakes."""
    answering = streamer(Recording(**options))
    events = await answering.open(QUESTION, reader=READER, request_id=UUID(REQUEST_ID))
    reader = AnswerEventReader()
    async for block in events:
        reader.feed(block)
    return reader.close()


async def test_openais_client_streams_the_answer() -> None:
    client = sdk(app_with(), "user-token")

    stream = await client.chat.completions.create(
        model="knowledge-base",
        messages=[{"role": "user", "content": QUESTION.text}],
        stream=True,
        stream_options={"include_usage": True},
    )
    parts = [chunk async for chunk in stream]

    content = "".join(
        chunk.choices[0].delta.content or "" for chunk in parts if chunk.choices
    )
    assert content == ANSWER
    assert [c.choices[0].finish_reason for c in parts if c.choices][-1] == "stop"
    assert parts[-1].choices == []
    assert parts[-1].usage is not None
    assert parts[-1].usage.total_tokens == USAGE.total_tokens
    assert {chunk.id for chunk in parts} == {parts[0].id}


async def test_the_stream_is_server_sent_events_named_for_the_request() -> None:
    response = await post(app_with(), STREAM, headers={"X-Request-ID": REQUEST_ID})

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["cache-control"] == "no-cache"
    assert response.headers["x-request-id"] == REQUEST_ID
    reply = strict_reply(response.content)
    assert reply.completion_id == f"chatcmpl-{UUID(REQUEST_ID).hex}"
    assert reply.content == ANSWER


async def test_an_answer_withdrawn_after_its_text_streams_only_the_message() -> None:
    # The model's text streams natively, then the policy finds it unsupported.
    final = reply_json(f"You get 99 days and a car. {MARKER}")
    expected = await native_answer(final=final)

    response = await post(app_with(model=Recording(final=final)), WITH_USAGE)

    assert expected.outcome is StreamOutcome.ABSTAINED
    assert expected.reason is AbstentionReason.UNSUPPORTED
    assert MARKER not in response.text
    reply = strict_reply(response.content)
    assert reply.content == reply_content(expected)
    assert reply.usage is not None
    assert reply.usage["total_tokens"] == USAGE.total_tokens


async def test_a_strict_client_and_a_native_client_rebuild_the_same_answer() -> None:
    expected = await native_answer()

    response = await post(app_with(), WITH_USAGE)

    reply = strict_reply(response.content)
    assert reply.content == reply_content(expected) == ANSWER
    assert expected.usage is not None
    assert reply.usage == {
        "prompt_tokens": expected.usage.input_tokens,
        "completion_tokens": expected.usage.output_tokens,
        "total_tokens": expected.usage.total_tokens,
    }


async def test_an_abstention_without_the_model_has_zero_usage() -> None:
    empty = Asked(FoundEvidence(build_evidence([]), EvidenceSignals(0, None, None)))
    model = Recording()

    response = await post(app_with(model=model, source=empty), WITH_USAGE)

    reply = strict_reply(response.content)
    assert reply.content  # the fixed message of an empty search
    assert reply.usage == {
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
    }
    assert model.prompts == []


async def test_a_failure_after_the_headers_is_an_error_event() -> None:
    model = Recording(error=ChatModelRateLimited("slow down"))

    response = await post(app_with(model=model), STREAM)

    assert response.status_code == 200
    assert "slow down" not in response.text
    reply = strict_reply(response.content)
    assert reply.error == {
        "message": "Service capacity was exceeded",
        "type": "rate_limit_error",
        "param": None,
        "code": "capacity_exceeded",
    }
    assert (reply.content, reply.done) == ("", False)


async def test_openais_client_raises_the_error_event() -> None:
    model = Recording(error=ChatModelRateLimited("slow down"))
    client = sdk(app_with(model=model), "user-token")

    stream = await client.chat.completions.create(
        model="knowledge-base",
        messages=[{"role": "user", "content": QUESTION.text}],
        stream=True,
    )
    with pytest.raises(openai.APIError) as raised:
        async for _chunk in stream:
            pass

    assert raised.value.code == "capacity_exceeded"


async def test_a_failure_before_the_stream_is_still_an_http_error() -> None:
    source = Asked(error=ConnectionError("search is down"))

    response = await post(app_with(source=source), STREAM)

    assert response.status_code >= 500
    assert error_of(response)["type"] == "server_error"
    assert "search is down" not in response.text


@pytest.mark.parametrize(
    ("body", "code", "param"),
    [
        (
            {**ASK, "stream_options": {"include_usage": True}},
            "invalid_request",
            "stream_options",
        ),
        (
            {**ASK, "stream": False, "stream_options": {"include_usage": True}},
            "invalid_request",
            "stream_options",
        ),
        (
            {**STREAM, "stream_options": {"include_obfuscation": True}},
            "unsupported_parameter",
            "stream_options",
        ),
        (
            {**STREAM, "stream_options": {"include_usage": "yes"}},
            "invalid_request",
            "stream_options",
        ),
        ({**ASK, "stream": "true"}, "invalid_request", "stream"),
    ],
)
async def test_stream_options_are_checked_before_anything_runs(
    body: dict[str, Any], code: str, param: str
) -> None:
    source = Asked()

    response = await post(app_with(source=source), body)

    assert response.status_code == 400
    error = error_of(response)
    assert (error["code"], error["param"]) == (code, param)
    assert source.questions == []


async def test_streaming_with_empty_options_streams_without_usage() -> None:
    response = await post(app_with(), {**STREAM, "stream_options": {}})

    reply = strict_reply(response.content)
    assert (reply.content, reply.usage) == (ANSWER, None)


async def test_a_client_that_leaves_mid_answer_closes_the_model(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    model = Recording(hold=2)
    body = json.dumps(STREAM).encode()
    parts = [{"type": "http.request", "body": body, "more_body": False}]
    sent: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        if parts:
            return parts.pop(0)
        # The client leaves while the model is still writing.
        await model.waiting.wait()
        return {"type": "http.disconnect"}

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    await asyncio.wait_for(
        app_with(model=model)(raw_scope([]), receive, send), timeout=2
    )

    assert sent[0]["status"] == 200
    written = b"".join(m.get("body", b"") for m in sent[1:])
    assert b"[DONE]" not in written
    assert model.closed
    (ended,) = [r for r in caplog.records if r.getMessage() == "answer stream ended"]
    assert ended.answer_stream["outcome"] == "cancelled"  # type: ignore[attr-defined]


async def test_a_client_that_leaves_before_the_stream_is_a_499() -> None:
    source, model = Asked(wait=True), Recording()
    body = json.dumps(STREAM).encode()
    parts = [{"type": "http.request", "body": body, "more_body": False}]
    sent: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        if parts:
            return parts.pop(0)
        await asyncio.sleep(0.05)
        return {"type": "http.disconnect"}

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    await asyncio.wait_for(
        app_with(model=model, source=source)(raw_scope([]), receive, send), timeout=2
    )

    assert sent[0]["status"] == 499
    assert source.cancelled
    assert model.prompts == []


async def test_a_streamed_request_without_answering_is_a_503() -> None:
    response = await post(app_with(answering=False), STREAM)

    assert response.status_code == 503
    assert error_of(response)["code"] == "answering_unavailable"


async def test_the_raw_bytes_are_utf_8_without_ascii_escapes() -> None:
    blocks = answer_stream("Кожен працівник ", "отримує 24 дні.")

    raw = await translated(blocks)

    assert "Кожен працівник".encode() in raw


# --- The adapter's own record of delivery --------------------------------------------


def chat_record(caplog: pytest.LogCaptureFixture) -> dict[str, Any]:
    (record,) = [r for r in caplog.records if r.getMessage() == "chat stream ended"]
    return record.chat_stream  # type: ignore[attr-defined, no-any-return]


@pytest.mark.parametrize(
    ("blocks", "outcome"),
    [
        (answer_stream(), "completed"),
        (answer_stream()[:-1], "failed"),
    ],
    ids=["done", "error"],
)
async def test_the_record_says_how_the_stream_ended(
    blocks: list[bytes], outcome: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)

    await translated(blocks)

    assert chat_record(caplog) == {
        "completion_id": f"chatcmpl-{NATIVE_REQUEST_ID.hex}",
        "outcome": outcome,
    }


# Role, content, finish, `[DONE]`: closed after reading 0, 1, or all 4.
@pytest.mark.parametrize("read", [0, 1, 4])
async def test_a_stream_closed_before_its_end_is_recorded_cancelled(
    read: int, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    stream = chunk_stream(NativeEvents(answer_stream()))

    # Even after `[DONE]` was handed over: nobody asked for more.
    for _ in range(read):
        await anext(stream)
    await stream.aclose()

    assert chat_record(caplog)["outcome"] == "cancelled"


async def test_a_client_that_leaves_while_the_answer_is_written_is_cancelled(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    parts = [
        {
            "type": "http.request",
            "body": json.dumps(STREAM).encode(),
            "more_body": False,
        }
    ]
    sent: list[dict[str, Any]] = []
    stuck = asyncio.Event()

    async def receive() -> dict[str, Any]:
        if parts:
            return parts.pop(0)
        await stuck.wait()
        return {"type": "http.disconnect"}

    async def send(message: dict[str, Any]) -> None:
        if b'"content":"Every' in message.get("body", b""):
            # A slow client: the held Answer never finishes writing.
            stuck.set()
            await asyncio.Event().wait()
        sent.append(message)

    await asyncio.wait_for(app_with()(raw_scope([]), receive, send), timeout=5)

    assert ANSWER.encode() not in b"".join(m.get("body", b"") for m in sent[1:])
    assert chat_record(caplog)["outcome"] == "cancelled"
```

Перевірка: `uv run pytest tests/test_compatible_chat_stream.py -q` дає `36 passed`.

## Крок 8 — Зламати навмисно

У цьому кроці програмувати не треба.

Цей крок доводить, що тести стережуть найважливіші обіцянки. Робіть по одній зміні в `src/knowledge_service/compatibility/chat_stream.py`, запускайте, записуйте результат і скасовуйте зміну вручну. Не використовуйте `git checkout` на файлі з незакоміченою роботою: він її викидає.

Щоразу запускайте з вимкненим байткодом, щоб Python не взяв старий скомпільований файл:

```bash
PYTHONDONTWRITEBYTECODE=1 uv run pytest -p no:cacheprovider tests/test_compatible_chat.py tests/test_compatible_chat_stream.py tests/test_app_authentication.py -q
```

| Зміна | Очікується |
|---|---|
| Надсилати текст наживо: під перевіркою `METADATA` додайте `if event.name is EventName.TEXT_DELTA: yield self._chunk({"content": event.data.text})`, а остаточний вміст надсилайте лише тоді, коли результат не `ANSWERED` | `5 failed, 397 passed` |
| Додайте `yield DONE` одразу після `yield _data(self._failed(answer))` | `4 failed, 398 passed` |
| В `aclose` замініть `await self._events.aclose()` на `pass` | `2 failed, 400 passed` |
| Перенесіть `outcome = "completed"` над `yield DONE` | `1 failed, 401 passed` |

Після скасування кожної зміни: `402 passed`.

Що спростувало б дизайн: будь-який байт тексту, який нативний клієнт замінив би, доходить до OpenAI-клієнта; стрим зі збоєм закінчується `[DONE]`; відновлений текст стриму відрізняється від тексту нативного клієнта; модель далі генерує після того, як клієнт пішов; або запис "chat stream ended" каже `completed`, коли `[DONE]` не забрали.

## Крок 9 — Оновити архітектуру й модель загроз

У цьому кроці програмувати не треба.

Документи мають казати, що адаптер тепер приймає і як він стримить.

У `docs/architecture.md`, в абзаці, що починається з `` `POST /openai/v1/chat/completions` answers one chat ``, замініть перші п'ять рядків на:

```markdown
`POST /openai/v1/chat/completions` answers one chat with one native
Question. The same bearer check and `ask_questions` run before the body
is read, and the body is capped at 1 MiB. The request may hold only
`model`, `messages`, `stream`, `stream_options` with `include_usage`,
and `n: 1`; any other parameter,
```

Після цього абзацу (він закінчується на "never a 200 with part of an answer.") додайте порожній рядок і:

```markdown
With `stream: true`, the same checks run and the native stream is
opened; a failure before that is still an HTTP error. The response is
OpenAI's Server-Sent Events: a role chunk as soon as the native stream
starts, then the Answer's text or the abstention's fixed message, a
chunk with `finish_reason: "stop"`, a usage chunk only when
`stream_options.include_usage` asks for it, and `data: [DONE]`. The
text is held until the native decision, because a native client
replaces streamed text when the stream abstains or fails, and an
OpenAI client can only add to it. A failure after the headers is one
`data: {"error": ...}` event in OpenAI's error shape and no `[DONE]`.
A client that leaves closes the native stream, so the model stops. The
native record says `completed` once the adapter has read the decision,
so the adapter logs "chat stream ended" as well: `completed` only once
`[DONE]` was written, `failed` after an error event, else `cancelled`.
```

У `docs/threat-model.md`, у таблиці точок входу, у рядку для `` `POST /openai/v1/chat/completions` `` замініть початок останньої клітинки, до "are accepted,", на:

```markdown
Answers the newest user message as one native Question, as one body or, with `stream: true`, as OpenAI's Server-Sent Events that send the text only after the native decision. Needs a bearer token and `ask_questions` before the body is read; the body is capped at 1 MiB. Only `model`, `messages`, `stream`, `stream_options` with `include_usage`, and `n: 1` are accepted,
```

Потім замініть наступний рядок

```markdown
| Streaming chat completions, citations through the adapter, Open WebUI | Users | M09-T06 to M09-T08 |
```

на:

```markdown
| Citations through the adapter, Open WebUI | Users | M09-T07 to M09-T08 |
```

Перевірка: `make docs-check` завершується з кодом 0.

## Крок 10 — Прогнати перевірки й написати докази

У цьому кроці програмувати не треба.

Додайте нові файли в git до запуску хуків: pre-commit дивиться лише на файли, які відстежує git.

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

На прототипі вони дали: 379 файлів уже відформатовано, усі перевірки пройшли, 0 помилок, docs-check із кодом 0 і `3849 passed` модульних тестів. Інтеграційний набір на прототипі не запускали. Цей урок не додає інтеграційних тестів, тож він має пройти, як і раніше (`952 passed` у M09-T05), з піднятими Keycloak і Redis.

Потім своїми словами напишіть `docs/evidence/M09-T06-streaming-chat-completions.md`:

- інваріант: OpenAI-клієнт отримує саме те, що залишає нативний клієнт, і ніколи — текст, який нативний клієнт замінив би;
- власники: `compatibility/chat_stream.py` — обрамлення, притримування й запис про доставку; `app.py` — порядок і збої до заголовків; нативний процес — відповідь, доступ, аудит і дедлайн моделі;
- ваші передбачення з кроку 1 і що сталося насправді;
- обрамлення: послідовність фрагментів для Answer, утримання і збою, з `include_usage` і без нього;
- скасування й повтор: до стриму — 499; під час нього модель закривається, і обидва записи кажуть `cancelled`; поки пишеться притриманий текст, нативний запис каже `completed`, а запис адаптера — `cancelled` (блок 4); повторний запит — це нове Question;
- зовнішні виклики: власних адаптер не робить; нативний 30-секундний дедлайн обмежує пошук і модель;
- навмисні поломки з кроку 8 і результати перевірок;
- відомі обмеження і що спростувало б дизайн.

## Чекліст завершення

- [ ] Python-клієнт OpenAI з `stream=True` відновлює текст Answer, отримує `finish_reason` `stop`, а з `include_usage` — останній фрагмент із нарахованими токенами.
- [ ] Суворий клієнт відновлює той самий текст, що й нативний клієнт із того самого нативного стриму: для Answer, для утримання і для будь-якого тексту, який пробує Hypothesis.
- [ ] Текст, який нативний стрим надіслав перед утриманням чи помилкою, ніколи не з'являється в байтах адаптера.
- [ ] Збій до стриму — це HTTP-помилка у форматі OpenAI; збій після — одна подія `data: {"error": ...}` і жодного `[DONE]`, і клієнт OpenAI підіймає її як `APIError`.
- [ ] `stream_options` приймається лише з `stream: true` і може містити лише `include_usage`.
- [ ] Клієнт, що пішов посеред відповіді, закриває стрим моделі, і нативний запис завершується `cancelled`; клієнт, що пішов до стриму, отримує 499.
- [ ] "chat stream ended" каже `completed`, лише коли `[DONE]` забрали.
- [ ] `tests/test_compatible_chat_stream.py` дає `36 passed`; чотири навмисні поломки падають, як у кроці 8, а відновлений код проходить.
- [ ] `docs/architecture.md` і `docs/threat-model.md` оновлено, і кожна перевірка з кроку 10 проходить, хуки теж.
- [ ] Файл доказів написано своїми словами.

## Питання для роздумів

1. Модель пише «You get 99 days and a car.», а потім політика утримується. Пройдіть моменти: що показує нативний клієнт у кожен із них і що показав би OpenAI-клієнт, якби адаптер надсилав текст у міру надходження? Чому нативний клієнт може це виправити, а OpenAI-клієнт — ні?
2. Через притримування OpenAI-клієнт нічого не бачить, поки модель пише. Що втрачає користувач і що треба було б виміряти, перш ніж вирішити все ж надсилати текст наживо?
3. Модель обмежила частоту посередині. Чому маршрут із T05 відповідає 429, а стримінговий маршрут мусить відповісти 200 і покласти помилку всередину стриму?
4. Клієнт ігнорує об'єкти `error`. Якби адаптер закінчував стрим зі збоєм на `[DONE]`, що подумав би цей клієнт?
5. Нативний запис каже `completed`, а запис адаптера — `cancelled`. Який із них правий і для кого? Чому ми додали запис в адаптері, а не змінили нативний стрим?
6. Який тест упав би першим, якби хтось пізніше «оптимізував» адаптер, щоб пересилати події `text_delta` одразу? Що цей тест підкладає і де він його шукає?
