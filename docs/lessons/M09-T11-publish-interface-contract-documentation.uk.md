# M09-T11 — Опублікувати документацію контракту інтерфейсу

Англійська версія, яка є джерелом правди: [M09-T11-publish-interface-contract-documentation.md](M09-T11-publish-interface-contract-documentation.md)

Завдання: [M09-T11 — Publish interface contract documentation](../curriculum/milestones/M09-product-interfaces/M09-T11-publish-interface-contract-documentation.md)

## Що ви зробите

Цей урок робить API, який ви збудували в M09, придатним для іншої людини без читання коду. Сервіс уже публікує документ OpenAPI на `/openapi.json`. Але там стоїть версія `0.1.0`, і ніде не сказано, що маршрутам потрібен токен. Ніщо не пояснює клієнтові, як отримати токен, які запити можна безпечно повторити і як виглядає потік Answer. Після уроку в Git лежить перевірений файл OpenAPI, посібник з API показує робочі приклади, а тести тримають обидва правдивими.

Конкретний приклад. Колега хоче отримати список Sources зі скрипта:

```text
Before: GET /openapi.json   -> version 0.1.0, no security on any route
        curl $API/v1/sources -> 401; how do I get a token? nothing says
        a route gains a 429 in M09-T10 -> nobody sees the contract change

After:  docs/api/openapi.json -> version 1.0.0, bearer scheme on every /v1 route,
                                 each route names the roles that may call it
        make -s token WHO=bob -> a five-minute token for the local Keycloak
        docs/api/README.md    -> curl examples, errors, paging, retries, the stream
        a route changes        -> a test fails until `make openapi` updates the file,
                                 and the file's diff shows the change in review
```

Цей урок містить і програмування, і письмо. Кроки 2–5 і 7 змінюють код або тести. Крок 6 пише посібник з API, Крок 8 оновлює два документи, Крок 1 — читання, Крок 9 запускає приклади й перевірки.

| Що просить завдання | Де це зроблено |
|---|---|
| Згенерувати й переглянути OpenAPI | Блоки 1–4; Кроки 2, 3, 4 |
| Приклади SSE | Блок 5; Крок 6 (записаний зі справжнього запуску) і Крок 7 (перевіряє справжній читач потоку) |
| Обмеження сумісного протоколу | Крок 6, розділ «OpenAI-compatible adapter» |
| Настанови з автентифікації | Блок 6; Кроки 5 і 6 |
| Настанови з посторінкового читання, помилок, ідемпотентності | Блоки 7 і 8; Крок 6 |
| Споживач запускає приклади, не читаючи коду | Крок 9 |
| Артефакти мають версію і не містять зайвого | Блоки 3 і 4; Крок 7 |

Терміни цього уроку:

- **Контракт** (contract): усе, на що покладається клієнт: шляхи, методи, поля, коди статусу, коди помилок і поведінка на кшталт «другий виклик відповідає 409».
- **Документ OpenAPI** (OpenAPI document): JSON-файл, що описує контракт HTTP API у стандартній формі, щоб інструменти могли його показати або згенерувати з нього код клієнта. FastAPI будує такий документ з ваших маршрутів.
- **Розходження** (drift): код і його опис більше не збігаються, як карта, намальована до того, як проклали нову дорогу.
- **Ідемпотентний** (idempotent): надіслати запит двічі — те саме, що один раз, як двічі натиснути кнопку ліфта.
- **Схема безпеки** (security scheme): частина документа OpenAPI, що каже, як клієнт доводить, хто він; тут це bearer-токен у заголовку `Authorization`.

## Перед початком

Кожен блок нижче пояснює одне рішення, на яке спирається код: що ламається без нього і чому виправлення працює.

### 1. Контракт змінюється, і ніхто цього не бачить

**Ситуація.** У M09-T10 ви додали 429 до восьми маршрутів. Колега згенерував клієнта з `/openapi.json` за тиждень до того.

**Що відбувається сьогодні:**

| Коли | Ви | Клієнт колеги | Що існує |
|---|---|---|---|
| День 1 | запускаєте застосунок | завантажує `/openapi.json`, генерує код | документ живе лише в пам'яті запущеного застосунку |
| День 5 | додаєте 429 до восьми маршрутів, комітите `app.py` | досі має документ з Дня 1 | diff у Git показує Python, а не контракт |
| День 6 | переглядаєте коміт | | ніхто ніде не читає «контракт отримав 429» |
| День 9 | | отримує 429, який ніколи не обробляє, і падає | |

**Прихований факт.** FastAPI будує документ OpenAPI з ваших маршрутів, коли хтось уперше просить `/openapi.json`, і тримає його лише в пам'яті цього процесу. Файлом він не стає ніколи. Тож зміну контракту бачить лише той, хто читає Python і уявляє документ.

**Наскільки це погано тут.** Сьогодні шкода мала: єдиний клієнт — ви. Але M10 додає маршрути оцінювання, а пізніші етапи — агентів і адаптер MCP. Кожна зміна поля чи коду помилки так само проскочила б повз перегляд.

**Виправлення.** Записати документ у файл `docs/api/openapi.json`, що лежить у Git, і додати тест, який падає, поки файл і застосунок розходяться.

```text
Before: route changes -> app.py diff only
After:  route changes -> test fails -> `make openapi` -> app.py diff + openapi.json diff
                                                       (the contract change, readable)
```

**Аналогія.** План поверху на стіні будинку: коли хтось переносить стіну, план треба перемалювати, перш ніж інспектор поставить підпис.

### 2. FastAPI не бачить наших перевірок токена й ролі

**Ситуація.** `GET /v1/sources` потребує токена користувача з роллю `content-manager`. Відкрийте `/docs` у сьогоднішньому застосунку: біля маршруту немає замка і ні слова про ролі.

**Що відбувається сьогодні.** Кожен маршрут викликає `authenticate(request)` і `require(caller.roles, ...)` усередині свого обробника. FastAPI пише документ OpenAPI з того, що бачить: параметрів шляху, моделі тіла й залежностей, оголошених у сигнатурі функції. Перевірку всередині тіла функції він не бачить.

**Прихований факт.** Ми перевіряємо всередині обробника навмисно. M07 зафіксував порядок перевірок: токен, потім роль, потім усе інше, щоб абонент без ролі нічого не дізнався про ID чи тіла. Власний спосіб FastAPI, залежність `Security(HTTPBearer())`, працює до обробника і, коли заголовка немає, відповідає власним тілом помилки FastAPI. Це замінило б нашу форму `ErrorResponse` і виклик RFC 6750 `WWW-Authenticate` чимось іншим.

**Наскільки це погано тут.** Клієнт, що читає документ, вважає маршрути відкритими. Генератор коду створює клієнта, який не надсилає токена.

**Виправлення.** Залишити перевірки там, де вони є, і додати відсутні факти в документ після того, як FastAPI його збудує. Таблиця маршрутів в `api_routes.py` уже знає Operation кожного маршруту, тож невелика функція `documented` додає:

| Що додається до кожного обслуговуваного маршруту `/v1` | Звідки |
|---|---|
| `security: [{"bearer": []}]` | кожен маршрут `/v1` потребує токена |
| `summary` | короткий опис з рядка таблиці, наприклад «Register a Source» |
| `description` з назвами ролей | `PERMISSIONS` у `roles.py` |

```python
# Before: FastAPI's document as it is
app = FastAPI(title="knowledge-service", redirect_slashes=False)

# After: the same document, plus what only the route table knows
def contract() -> dict[str, Any]:
    if app.openapi_schema is None:
        app.openapi_schema = documented(get_openapi(...))
    return app.openapi_schema

app.openapi = contract
```

Обробка запитів не змінюється ніяк. Змінюється лише їхній опис.

### 3. Один застосунок — одне написання файлу

**Ситуація.** Тест порівнює файл у Git з тим, що застосунок створює зараз. Якби два створення могли дати різні байти, тест падав би випадково.

**Прихований факт.** Python зберігає ключі словника в порядку додавання, а FastAPI додає їх у порядку оголошення маршрутів. JSON дозволяє будь-який порядок ключів і будь-які відступи. Тож `json.dumps` потребує двох сталих рішень: `sort_keys=True` і `indent=2`. Прототип дав той самий SHA-1 за чотирьох різних seed хешування, в окремих процесах.

**Що порівнює тест.** Байти, а не текст. Читання через `read_text()` тихо перетворило б закінчення рядків Windows на `\n`, тож файл, збережений з `\r\n`, усе одно пройшов би. Тест читає через `read_bytes()`.

**Нічого зайвого.** Файл не має містити нічого про одну конкретну машину. У ньому немає `servers`, немає `localhost`, немає токена й немає маршруту `/openai/v1`. Тест перевіряє кожне з цього.

### 4. Версія, яка щось означає

**Ситуація.** Сьогодні документ каже `0.1.0` — значення FastAPI за замовчуванням. Клієнт не може зрозуміти, чи змінився контракт.

**Рішення.** `API_VERSION = "1.0.0"` в `api_routes.py`, поруч з `API_PREFIX = "/v1"`. Тест перевіряє, що старший номер збігається з префіксом.

| Зміна | Нова версія | Шлях |
|---|---|---|
| Додано маршрут, поле або код помилки | `1.0.0` на `1.1.0` | досі `/v1` |
| Поле прибрано або код помилки перейменовано | `2.0.0` | новий `/v2`, а `/v1` працює далі |

Тест не може дізнатися, чи підняли ви молодший номер для додавання. Це лишається правилом перегляду, і diff `openapi.json` — те, що читає рецензент, щоб його застосувати.

### 5. Приклади в посібнику можуть брехати

**Ситуація.** Посібник показує `curl -s "$API/v1/job-decisions"` і повний потік Answer. Наступного місяця хтось перейменує маршрут, або в потоці з'явиться нова подія.

**Прихований факт.** Markdown ніколи не виконується. Хибний приклад виглядає точно як правильний, доки читач не вставить його і не побачить помилку.

**Виправлення.** Тести читають посібник і звіряють його зі справжнім кодом:

| Що показує посібник | Що робить тест |
|---|---|
| Таблиця маршрутів | розбирає кожен рядок, хоч би як він був відформатований, і порівнює метод, шлях і ролі з обслуговуваними маршрутами, кожен рівно раз |
| Кожна команда `curl` | знаходить метод і шлях і вимагає справжнього маршруту для цього методу; ID у шляху має бути `$ЗМІННОЮ`, тож `/v1/sources/enable` не пройде як `/v1/sources/{source_id}` |
| Потік відповіді | передає його `AnswerEventReader`, тому самому читачеві, яким тести перевіряють сервер, і вимагає потоку з відповіддю та версією `"2"` |
| Потік помилки | вимагає потоку, що завершився помилкою, з версією `"2"` і `"retry":"caller"` |
| Тіло помилки | вимагає точно того коду й повідомлення, які сервіс надсилає без токена |

Незалежна перевірка атакувала першу версію цих тестів. Хибні ролі, дубль рядка, URL в одинарних лапках і хибний метод тоді проходили. Кожна з цих атак тепер ламає тест із назвою; Крок 9 показує, як повторити кілька з них.

### 6. Токен для `curl`

**Ситуація.** Споживач хоче запускати `curl` проти локального API від імені bob.

**Прихований факт.** Локальний realm Keycloak не має входу за паролем напряму (password grant): для клієнта `open-webui` `directAccessGrantsEnabled` дорівнює false. Увійти можна лише через вхід у браузері, коли Keycloak показує форму і перенаправляє назад з кодом. Інтеграційні тести вже автоматизують цей вхід у `tests/keycloak_flow.py`.

**Рішення.** `scripts/local_token.py` повторно використовує цей помічник і друкує лише токен доступу, тож працює `TOKEN="$(make -s token WHO=bob)"`. Помилки йдуть у stderr і ніколи не містять пароля.

Дві пастки, на які натрапив прототип:

- `USER` у shell уже містить ваше ім'я входу.
- GNU make заздалегідь визначає `AS = as` (асемблер), тож `AS ?= alice` ніколи не спрацьовує, і `make token` увійшов би як користувач на ім'я `as`.

Тому змінна називається `WHO`. Значення в рецепті взяте в лапки, тож `WHO='bob; echo hi'` доходить до скрипта як одне дивне ім'я, а не як друга команда.

### 7. Безпечне повторення без Idempotency-Key

**Ситуація.** Запит клієнта не дочекався відповіді. Клієнт не знає, чи сервіс виконав роботу.

| Запит, що не дочекався відповіді | Клієнт надсилає його ще раз | Результат |
|---|---|---|
| `POST /v1/questions` | друге Question | дві Answers, два платні виклики моделі, два записи аудиту |
| `POST /v1/sources/{id}/synchronizations` | другий запуск | 200 з уже відкритим Job; нічого нового в черзі |
| `POST /v1/sources` | те саме тіло | 409 `source_exists`; нічого не створено двічі |
| `PUT .../feedback` з `up` | та сама оцінка | 200; нічого не записано, другого запису аудиту немає |

**Прихований факт.** Сервіс не має заголовка `Idempotency-Key` і не пам'ятає запитів. Кожен маршрут безпечний чи небезпечний для повторення через те, що він робить: синхронізація спершу шукає відкритий Job, Sources мають унікальну пару kind і location, оцінка — це upsert, що пропускає незмінене значення.

**Рішення.** Таблиця маршрутів у посібнику отримує стовпець «Repeat», що каже це для кожного маршруту. Вона не вигадує ключа, якого сервіс не підтримує.

### 8. Повторити retry Job двічі — небезпечно

**Ситуація.** carol повторює Job, що впав, і відповідь не приходить вчасно.

**Що відбувається.** Retry знову відкриває той самий Job, а не створює новий. Поки Job у черзі або виконується, другий retry відповідає 409. Якщо worker уже виконав його і Job знову опинився у статусі failed, другий retry відкриє його ще раз.

**Рішення.** Таблиця каже «Not safe», а посібник радить адміністраторові спершу перевірити `GET /v1/job-decisions`. `GET /v1/jobs/{job_id}` carol не допоможе: він потребує ролі `content-manager`, якої вона не має. Перевірка спіймала пораду першої чернетки «прочитати Job натомість».

### Відомі обмеження

- **Поки що без ID Conversations.** `POST /v1/questions` не зберігає Conversation, тож клієнт не може отримати ID, потрібні маршрутам видалення й оцінювання. Посібник про це каже.
- **Скрипти не перевіряються на типи.** `include` у Pyright — це `src` і `tests`. `scripts/local_token.py` імпортує нетипізований тестовий помічник через `sys.path`, що суворий режим відхилив би. Ruff його все одно перевіряє.
- **Скрипт токена позичає тестовий помічник.** Він працює лише з повної копії репозиторію, а саме там і існує локальний Keycloak.

## Крок 1 — Прочитати й передбачити

**Без програмування на цьому кроці.** Ви дивитеся на контракт очима стороннього і записуєте, чого бракує. Наступні кроки закривають саме ці прогалини.

Запустіть локальний стек (`make keycloak-up`, `make redis-up`, `make demo-db`, `make api`), потім:

```bash
curl -s http://127.0.0.1:8000/openapi.json | python3 -m json.tool | head -20
curl -s http://127.0.0.1:8000/openapi.json | python3 -c "import json,sys; d=json.load(sys.stdin); print(d['info']); print(d['paths']['/v1/sources']['post'].get('security'), d['paths']['/v1/sources']['post']['summary'])"
```

Очікувано: `{'title': 'knowledge-service', 'version': '0.1.0'}`, потім `None Register Source`.

Відкрийте `http://127.0.0.1:8000/docs` у браузері. Запишіть три передбачення:

1. Який маршрут згенерований файл покаже першим і чому? (Підказка: `sort_keys`.)
2. Що після Кроку 3 `/docs` покаже біля кожного маршруту `/v1`?
3. Якщо ви додасте поле до `SourceView` і забудете `make openapi`, який тест упаде і що його повідомлення скаже зробити?

## Крок 2 — Навчити документ того, що знає таблиця маршрутів

**Крок з програмуванням.** Відредагуйте `src/knowledge_service/api_routes.py`.

**Простими словами.** Тут з'являється версія контракту і функція, що бере документ FastAPI і доповнює те, чого FastAPI не бачить. Для кожного маршруту, який обслуговує сервіс, вона позначає, що потрібен токен, копіює короткий опис з таблиці маршрутів і називає ролі, яким дозволено виклик. Якщо для обслуговуваного маршруту немає жодної ролі, вона відмовляє, щоб зламана таблиця не дала документ зі словами «дозволено: нікому».

| Що | Містить або робить |
|---|---|
| `API_VERSION` | `"1.0.0"`; старший номер збігається з `API_PREFIX` |
| `BEARER` | назва схеми безпеки в документі |
| `documented(document)` | додає схему, а для кожного обслуговуваного маршруту — security, короткий опис і ролі; кидає `ValueError`, коли жодна роль не дозволяє маршрут |

Змініть імпорти вгорі:

```python
from enum import StrEnum
from typing import Any

from knowledge_service.roles import PERMISSIONS, Operation
```

Додайте дві константи одразу під `API_PREFIX = "/v1"`:

```python
# The version of the published contract. Its major number is the one in
# API_PREFIX. Raise the minor number for an added route, field, or error
# code; anything that breaks a working client needs a new major and prefix.
API_VERSION = "1.0.0"
# The name of the bearer token scheme in the OpenAPI document.
BEARER = "bearer"
```

Додайте `documented` одразу після `served_routes`:

```python
def documented(document: dict[str, Any]) -> dict[str, Any]:
    """FastAPI's OpenAPI `document`, plus what only the route table knows.

    Each route checks its token and role inside its handler, so FastAPI
    cannot see either. Every served route gets the bearer scheme, the
    summary from its row, and the Application Roles that permit its
    Operation. A served route missing from `document` raises `KeyError`,
    and one whose Operation no role permits raises `ValueError`.
    """
    components: dict[str, Any] = document.setdefault("components", {})
    components["securitySchemes"] = {
        BEARER: {"type": "http", "scheme": "bearer", "bearerFormat": "JWT"}
    }
    for route in served_routes():
        operation: dict[str, Any] = document["paths"][route.path][route.method.lower()]
        roles = ", ".join(
            f"`{role}`"
            for role, operations in PERMISSIONS.items()
            if route.operation in operations
        )
        if not roles:
            raise ValueError(f"no role permits {route.operation}")
        operation["summary"] = route.summary
        operation["description"] = (
            f"Needs a bearer token with a role that permits `{route.operation}`: "
            f"{roles}."
        )
        operation["security"] = [{BEARER: []}]
    return document
```

`document["paths"][route.path][route.method.lower()]` кидає `KeyError` для обслуговуваного маршруту, якого застосунок не має. Це навмисно: `test_api_routes.py` уже падає в такому разі, а аварія помітніша за тихо неповний документ.

**Перевірка.** `uv run python -c "from knowledge_service.api_routes import API_VERSION; print(API_VERSION)"` друкує `1.0.0`.

## Крок 3 — Віддавати доповнений документ

**Крок з програмуванням.** Відредагуйте `src/knowledge_service/app.py`.

**Простими словами.** Застосунок отримує справжню версію й однорядковий опис і віддає доповнений документ замість простого документа FastAPI. Документ будується один раз, на перший запит, і зберігається. Обробка запитів не змінюється зовсім.

Додайте два імпорти поруч з наявними імпортами FastAPI і `answering.streaming`:

```python
from fastapi.openapi.utils import get_openapi
```

```python
from knowledge_service.api_routes import API_VERSION, documented
```

Додайте опис одразу над `# Where the OpenAI-compatible adapter lives`:

```python
# The first lines of the OpenAPI document; the guide holds the rest.
API_DESCRIPTION = (
    "The native API of the knowledge service. Authentication, errors, "
    "pagination, retries, and the Answer stream are described in "
    "docs/api/README.md in the repository."
)
```

У `create_app` замініть рядок `app = FastAPI(...)` і додайте `contract` одразу після `offered_model`:

```python
    app = FastAPI(
        title="knowledge-service",
        version=API_VERSION,
        description=API_DESCRIPTION,
        redirect_slashes=False,
    )
    offered_model = compatible_model or CompatibleModel()

    def contract() -> dict[str, Any]:
        """The OpenAPI document, built once, with the route table's additions."""
        if app.openapi_schema is None:
            app.openapi_schema = documented(
                get_openapi(
                    title=app.title,
                    version=app.version,
                    description=app.description,
                    routes=app.routes,
                )
            )
        return app.openapi_schema

    app.openapi = contract
```

`app.openapi = contract` замінює метод, який FastAPI викликає для `/openapi.json` і `/docs`. Власний `openapi()` у FastAPI так само кешує через `app.openapi_schema`; наш лише додає `documented`. Кожен виклик `create_app()` створює новий `FastAPI`, тож кешований документ не ділиться між застосунками в тестах.

**Перевірка.** Перезапустіть `make api` і знову виконайте другу команду з Кроку 1. Очікувано: `{'title': 'knowledge-service', 'description': '...', 'version': '1.0.0'}` і `[{'bearer': []}] Register a Source`. `/docs` тепер показує замок біля кожного маршруту `/v1` і кнопку «Authorize».

## Крок 4 — Записати документ у файл у Git

**Крок з програмуванням.** Створіть `src/knowledge_service/api_contract.py` і `scripts/export_openapi.py` і додайте ціль `make openapi`.

**Простими словами.** Перший файл перетворює документ застосунку на текст в одному сталому написанні, тож той самий застосунок завжди дає ті самі байти. Скрипт записує цей текст у `docs/api/openapi.json`. Після цього контракт лежить у Git як файл, і кожна наступна зміна видна як читабельний diff.

`api_contract.py` імпортує `create_app`, тож не може жити в `api_routes.py`: `app.py` імпортує `api_routes`, і зворотний імпорт утворив би цикл.

`src/knowledge_service/api_contract.py`:

```python
"""The native API's published contract: its OpenAPI document as a file.

`openapi_text` is the app's OpenAPI document in one fixed spelling, so the
same app always gives the same bytes. `scripts/export_openapi.py` writes it
to `OPENAPI_FILE`, and a test fails while the committed file differs.
"""

import json
from pathlib import Path
from typing import Final

from knowledge_service.app import create_app

# Relative to the repository root.
OPENAPI_FILE: Final = Path("docs/api/openapi.json")


def openapi_text() -> str:
    """The OpenAPI document as committed: sorted keys, two-space indent."""
    document = create_app().openapi()
    return json.dumps(document, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
```

`scripts/export_openapi.py`:

```python
"""Write the native API's OpenAPI document to docs/api/openapi.json."""

import sys
from pathlib import Path

from knowledge_service.api_contract import OPENAPI_FILE, openapi_text


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    target = root / OPENAPI_FILE
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(openapi_text(), encoding="utf-8")
    sys.stdout.write(f"wrote {OPENAPI_FILE}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

У `Makefile` додайте `openapi token` у рядок `.PHONY`, після `open-webui-reset`. Потім додайте цей розділ одразу над `# Combined checks and git hooks`, разом із ціллю `token` з Кроку 5, щоб редагувати файл один раз:

```make
# ---------------------------------------------------------------------------
# The published API contract (M09-T11)
# ---------------------------------------------------------------------------

openapi: ## Regenerate docs/api/openapi.json from the app
	uv run python scripts/export_openapi.py

# WHO, not USER or AS: the shell sets USER to your login name, and make
# itself sets AS to the assembler. Only the token reaches stdout, so
# TOKEN="$$(make -s token WHO=bob)" works.
WHO ?= alice
token: ## Print a five-minute access token for a local user (WHO=alice, bob, or carol)
	@uv run python scripts/local_token.py '$(WHO)'
```

Виконайте `make openapi`.

**Перевірка.** `docs/api/openapi.json` існує, має близько 2 600 рядків і починається з `"components"`. Виконайте `make openapi` ще раз: `git status` не показує нової зміни файлу.

## Крок 5 — Друкувати токен для `curl`

**Крок з програмуванням.** Створіть `scripts/local_token.py`. Ціль `make token` уже додана в Кроці 4.

**Простими словами.** Цей скрипт входить у локальний Keycloak від імені демо-користувача так само, як Open WebUI, з паролем, збереженим у `deploy/keycloak/.env`, і друкує лише токен доступу. Про будь-яку проблему він повідомляє в stderr, без секретів, з ненульовим кодом виходу. Після цього один рядок дає вам токен для будь-якого прикладу з `curl`.

`scripts/local_token.py`:

```python
"""Print a local Keycloak access token for one demo user, to try the API.

    TOKEN="$(uv run python scripts/local_token.py bob)"

It logs in the way Open WebUI does, with the user's password from the
Git-ignored deploy/keycloak/.env, and prints only the access token. The
token lasts five minutes. For local development only.
"""

import asyncio
import sys
from pathlib import Path

import httpx

# The login helper the integration tests use; tests/ is not a package.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from keycloak_flow import SECRETS, LoginRefused, local_secrets, log_in

PASSWORDS = {
    "alice": "KS_ALICE_PASSWORD",
    "bob": "KS_BOB_PASSWORD",
    "carol": "KS_CAROL_PASSWORD",
}


class MissingSecret(Exception):
    """deploy/keycloak/.env has no value of this name."""


async def access_token(username: str) -> str:
    secrets = local_secrets(SECRETS)
    for name in (PASSWORDS[username], "KS_OPEN_WEBUI_CLIENT_SECRET"):
        if name not in secrets:
            raise MissingSecret(name)
    async with httpx.AsyncClient(timeout=10) as client:
        tokens = await log_in(
            client,
            username,
            secrets[PASSWORDS[username]],
            client_secret=secrets["KS_OPEN_WEBUI_CLIENT_SECRET"],
        )
    return tokens.access_token


def main(arguments: list[str]) -> int:
    if len(arguments) != 1 or arguments[0] not in PASSWORDS:
        sys.stderr.write("usage: local_token.py alice|bob|carol\n")
        return 2
    if not SECRETS.exists():
        sys.stderr.write("no deploy/keycloak/.env: run make keycloak-up first\n")
        return 1
    try:
        token = asyncio.run(access_token(arguments[0]))
    except MissingSecret as missing:
        sys.stderr.write(
            f"deploy/keycloak/.env has no {missing}: run make keycloak-reset\n"
        )
        return 1
    except (httpx.HTTPError, LoginRefused) as error:
        sys.stderr.write(f"login failed: {type(error).__name__}: {error}\n")
        return 1
    sys.stdout.write(f"{token}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
```

Імпорт `keycloak_flow` стоїть після коду, а правило Ruff E402 зазвичай таке відхиляє. Ruff робить виняток для імпорту після зміни `sys.path`, тож коментар `noqa` не потрібен; у прототипі `noqa` був позначений як зайвий.

**Перевірка.**

```bash
TOKEN="$(make -s token WHO=bob)"; echo "${#TOKEN}"
curl -s -o /dev/null -w "%{http_code}\n" "http://127.0.0.1:8000/v1/sources?limit=1" -H "Authorization: Bearer $TOKEN"
make -s token WHO=mallory; echo "exit $?"
```

Очікувано: число понад 1 000, потім `200`, потім `usage: local_token.py alice|bob|carol` і `exit 2`.

**Застереження.** `make token` запускає `uv run`. Якщо ви працюєте в Git worktree, що ділить `.venv` з основною копією, `uv run` перенаправить спільне встановлення на worktree. Після цього виконайте `uv sync --locked` в основній копії.

## Крок 6 — Написати посібник з API

**Без програмування на цьому кроці.** Ви пишете `docs/api/README.md`, посібник для споживача, і записуєте для нього один справжній потік Answer.

Посібник іде в порядку, потрібному новачкові: запуск, автентифікація, маршрути, помилки, посторінкове читання, ліміти, Sources, потік, сумісний адаптер, відомі обмеження і те, як контракт лишається актуальним. Чотири частини перевіряє Крок 7, тож зберігайте їхню точну форму:

- рядки таблиці маршрутів: `` | `METHOD` | `/v1/path` | roles | Repeat | ``, з ролями точно так, як їх пише `documented`;
- кожен запит — команда `curl` у блоці `bash`, з базовою адресою як `"$API..."` і ID як `$ЗМІННИМИ`;
- три позначені приклади, кожен — рядок `<!-- example: name -->`, одразу за яким іде його блок коду;
- жодних Markdown-посилань на `openapi.json`: перевірка документації читає й цей файл уроку, де таке посилання не знайшло б цілі, тож посібник називає файл у зворотних лапках.

Запишіть власний потік відповіді з демо-корпусу. Це одне платне Question, значно дешевше за один цент:

```bash
API=http://127.0.0.1:8000
TOKEN="$(make -s token WHO=alice)"
curl -s -N -X POST "$API/v1/questions" -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -H "X-Request-ID: 3f2a9c4e-1b7d-4e8a-9f60-2c5d8e1a7b34" \
  -d '{"text":"How long does a VPN session last?"}'
```

Вставте те, що надрукує команда, під `<!-- example: answer-stream -->`, без останнього порожнього рядка. Ваші шматки тексту, ID і кількості токенів відрізнятимуться від посібника нижче; так і має бути, тест Кроку 7 читає будь-який справжній потік, який ви вставите.

Приклад потоку помилки не записати на замовлення, не зламавши сервіс посеред відповіді. Його створив власний `AnswerEventWriter` сервера для збою залежності, тож його байти точно такі, як надсилає сервер.

`docs/api/README.md`:

````markdown
# Knowledge service API guide

This guide is for a client of the knowledge service: a script, a web app, or
an OpenAI-compatible tool. It shows how to call the API on a local
deployment without reading the service's code.

The machine-readable contract is `openapi.json` next to this guide, the OpenAPI
3.1 document of the native API, version `1.0.0`. The running service also
serves it at `/openapi.json`, with a browsable view at `/docs`. This guide
adds what OpenAPI cannot say well: how to get a token, which requests are
safe to repeat, how an Answer streams, and what the OpenAI-compatible
adapter does not support.

## Run it locally

The API needs Keycloak for tokens, PostgreSQL with the demo corpus, and
Redis for rate limits. From the repository root:

```bash
make keycloak-up
make redis-up
make demo-db
make api
```

The API listens on `http://127.0.0.1:8000`. Every example below uses two
shell variables:

```bash
API=http://127.0.0.1:8000
TOKEN="$(make -s token WHO=alice)"
```

`curl -s "$API/health/ready"` answers `{"status":"ready"}` when the service
can reach its database. The health routes need no token.

## Authentication

Every route under `/v1` needs an access token from the local Keycloak in the
`Authorization: Bearer <token>` header. `make -s token WHO=<user>` logs a
demo user in and prints only the token. A token lasts five minutes; get a
new one when a request answers 401.

| User | Application Roles | Can call |
|---|---|---|
| `alice` | `user` | Questions, own Conversations and ratings |
| `bob` | `user`, `content-manager` | the above, plus Sources and synchronizations |
| `carol` | `user`, `administrator` | the above for users, plus Job decisions |

For a route that exists, the service checks each request in a fixed
order: the token, then the role, then the rate limit for routes that change
something, then the IDs and the body. So a caller without the role gets 403
even for a malformed ID, and learns nothing about the ID. A path or method
the API does not have answers 404 or 405 before any token check.

| Problem | Status | `code` | Extra header |
|---|---|---|---|
| No token | 401 | `unauthenticated` | `WWW-Authenticate: Bearer` |
| Expired, forged, or wrong-issuer token | 401 | `unauthenticated` | `WWW-Authenticate: Bearer error="invalid_token"` |
| Malformed `Authorization` header, or two of them | 400 | `invalid_request` | `WWW-Authenticate: Bearer error="invalid_request"` |
| Valid token, but no role permits the route | 403 | `forbidden` | none: another token for the same user has the same roles |
| Keycloak cannot be reached to check the token | 503 | `dependency_unavailable` | `Retry-After` |

## Routes

Each row is one route the service serves today. "Repeat" says what happens
when a client sends the same request twice, for example after a timeout.

| Method | Path | Role | Repeat |
|---|---|---|---|
| `POST` | `/v1/questions` | `user` | Not safe: each call is a new Answer and a new paid model call |
| `DELETE` | `/v1/conversations/{conversation_id}` | `user` | Safe: always 204, whether it existed or not |
| `PUT` | `/v1/conversations/{conversation_id}/messages/{message_id}/feedback` | `user` | Safe: the same rating twice changes nothing |
| `DELETE` | `/v1/conversations/{conversation_id}/messages/{message_id}/feedback` | `user` | Safe: 204 whether or not there was a rating |
| `GET` | `/v1/jobs/{job_id}` | `content-manager` | Safe: reads only |
| `GET` | `/v1/job-decisions` | `administrator` | Safe: reads only |
| `POST` | `/v1/jobs/{job_id}/retry` | `administrator` | Not safe: while the Job is queued or running a second call answers 409, but once it has failed again a second call runs it again |
| `POST` | `/v1/jobs/{job_id}/cancel` | `administrator` | Safe: a second call answers 409 `decision_not_allowed` and changes nothing |
| `GET` | `/v1/sources` | `content-manager` | Safe: reads only |
| `POST` | `/v1/sources` | `content-manager` | Safe: the second call answers 409 `source_exists` and creates nothing |
| `GET` | `/v1/sources/{source_id}` | `content-manager` | Safe: reads only |
| `PATCH` | `/v1/sources/{source_id}` | `content-manager` | Safe: the same body gives the same Source |
| `POST` | `/v1/sources/{source_id}/enable` | `content-manager` | Safe: an enabled Source stays enabled |
| `POST` | `/v1/sources/{source_id}/disable` | `content-manager` | Safe: a disabled Source stays disabled |
| `POST` | `/v1/sources/{source_id}/synchronizations` | `content-manager` | Safe: 202 when it queues a Job, 200 with the open Job when one is already open |
| `GET` | `/v1/sources/{source_id}/synchronizations` | `content-manager` | Safe: reads only |

The service has no `Idempotency-Key` header. The routes are safe to repeat
because of what they do, as the table says, not because the service
remembers a request.

Before repeating a retry, check `GET /v1/job-decisions`: a Job listed
there has failed for good and waits for a decision.

IDs are UUIDs spelled `xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx`, in lowercase
or uppercase hex digits. Any other spelling, such as one in braces, with a
`urn:uuid:` prefix, or without dashes, answers 422.

## Errors

Every error from a `/v1` route has one JSON shape: a `code` for programs, a
`message` for people, and the `request_id` of the request.

<!-- example: error-body -->
```json
{"code":"unauthenticated","message":"A valid access token is required","request_id":"85021c8f-1af4-4be4-8fa8-b6f573d8ef98"}
```

Send your own `X-Request-ID` header, a UUID, to choose the request ID; the
service uses it in the error, the Answer stream, and its logs. Without
one, the service makes one up. Messages are fixed text and never repeat a
value from the request.

| Status | `code` values | Meaning | What to do |
|---|---|---|---|
| 400 | `invalid_request` | The `Authorization` header is malformed | Fix the header |
| 401 | `unauthenticated` | No valid token | Get a new token |
| 403 | `forbidden` | No role of the caller permits this route | Do not retry |
| 404 | `source_not_found`, `job_not_found`, `answer_not_found`, `not_found` | Nothing with this ID, or no such path | Do not retry |
| 405 | `method_not_allowed` | The path exists, the method does not | Fix the method |
| 409 | `source_exists`, `source_needs_repair`, `source_disabled`, `job_already_open`, `job_running`, `decision_not_allowed` | The request does not fit the resource's current state | Read the resource, then decide |
| 413 | `request_too_large` | The body is over 64 KiB | Send less |
| 422 | `validation_error`, `invalid_source_settings` | A body, ID, or page parameter is not valid | Fix the request |
| 429 | `rate_limited`, `capacity_exceeded` | Too many requests, or the service is at capacity | Wait `Retry-After` seconds |
| 500 | `internal_error` | A defect in the service | Report the `request_id` |
| 503 | `dependency_unavailable`, `answering_unavailable`, `sources_unavailable`, `jobs_unavailable`, `conversations_unavailable`, `feedback_unavailable` | A service it needs is down | Wait `Retry-After` seconds when given |

A 404 never tells another user's resource from a missing one. For example,
`answer_not_found` is the same for a made-up ID, a deleted Answer, and
another user's Answer.

Retry only a 429 or a 503, and only after the `Retry-After` header's
seconds. A Question is paid work, so a client that retries every error
spends money on requests that cannot succeed.

## Pagination

Every `GET` of a list pages the same way. It takes `limit`, 1 to 100 and 50
by default, and `cursor`. It answers `{"items": [...], "next_cursor": ...}`,
newest first.

```bash
TOKEN="$(make -s token WHO=bob)"
curl -s "$API/v1/sources?limit=1" -H "Authorization: Bearer $TOKEN"
```

Pass `next_cursor` back as `cursor` for the next page; the last page has
`"next_cursor": null`. The cursor marks the last item of the page, so no
item is shown twice and no item that existed when you started is skipped.
An item added while you page is newer than your first page, so it appears
only when you start again from the first page. Treat the
cursor as opaque text: an edited one answers 422. Any other query
parameter, even `Limit`, and a parameter given twice also answer 422.

## Rate limits

Each user has an allowance per kind of work, counted by the user in the
token, never by address or token. Reading routes are not limited.

| Work | Routes | Burst, then |
|---|---|---|
| Questions | `POST /v1/questions`, `POST /openai/v1/chat/completions` | 5, then 1 every 6 seconds |
| Own Conversations | `DELETE` a Conversation, `PUT` and `DELETE` a rating | 30, then 1 every second |
| Sources | `POST`, `PATCH`, enable, disable | 10, then 1 every 6 seconds |
| Synchronizations | `POST /v1/sources/{source_id}/synchronizations` | 3, then 1 every 20 seconds |
| Job decisions | retry, cancel | 10, then 1 every 6 seconds |

Over the limit, the answer is 429 `rate_limited` with `Retry-After` in
whole seconds. The native and the compatible Questions share one allowance.
When Redis is down, limited routes answer 503 rather than run unlimited.

## Sources and synchronizations

Register a local folder as a Source (as `bob`). Its items are readable by
nobody until you name readers:

```bash
curl -s -X POST "$API/v1/sources" -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"kind":"local_directory","location":"/srv/handbook","display_name":"Handbook","default_principals":["group:engineering"]}'
```

It answers 201 with the Source and a `Location` header. `kind` is
`local_directory` or `confluence`; a body with an unknown field or a value
of the wrong JSON type answers 422. A principal is `user:<id>` or
`group:<id>` in the Source's own names; the worker's principal directory
maps them to Keycloak users and groups, and the demo's maps
`group:engineering` to `/engineering`. Take the `source_id` from the answer:

```bash
SOURCE_ID=<source_id from the answer>
curl -s -X PATCH "$API/v1/sources/$SOURCE_ID" -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" -d '{"display_name":"Engineering handbook"}'
curl -s -X POST "$API/v1/sources/$SOURCE_ID/synchronizations" -H "Authorization: Bearer $TOKEN"
```

A field left out of a `PATCH` keeps its value; `kind` and `location` never
change. Starting a synchronization answers 202 with the new Job and a
`Location: /v1/jobs/<job_id>` header, or 200 with the Job already open.
Follow the Job and the Source's history:

```bash
JOB_ID=<job_id from the answer>
curl -s "$API/v1/jobs/$JOB_ID" -H "Authorization: Bearer $TOKEN"
curl -s "$API/v1/sources/$SOURCE_ID/synchronizations" -H "Authorization: Bearer $TOKEN"
```

A Job stays `queued` until a worker runs it (`make worker`). An
administrator decides about a Job that failed for good:

```bash
TOKEN="$(make -s token WHO=carol)"
curl -s "$API/v1/job-decisions" -H "Authorization: Bearer $TOKEN"
curl -s -X POST "$API/v1/jobs/$JOB_ID/retry" -H "Authorization: Bearer $TOKEN"
```

## Streaming Answers

`POST /v1/questions` answers with Server-Sent Events (SSE): a response that
stays open and sends events one by one as the Answer is written. Use
`curl -N`, which prints each event as it arrives.

```bash
TOKEN="$(make -s token WHO=alice)"
curl -s -N -X POST "$API/v1/questions" -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -H "X-Request-ID: 3f2a9c4e-1b7d-4e8a-9f60-2c5d8e1a7b34" \
  -d '{"text":"How long does a VPN session last?"}'
```

This is a real stream from the demo corpus:

<!-- example: answer-stream -->
```text
id: 0
event: metadata
data: {"version":"2","request_id":"3f2a9c4e-1b7d-4e8a-9f60-2c5d8e1a7b34"}

id: 1
event: text_delta
data: {"text":"VPN"}

id: 2
event: text_delta
data: {"text":" sessions"}

id: 3
event: text_delta
data: {"text":" last"}

id: 4
event: text_delta
data: {"text":" "}

id: 5
event: text_delta
data: {"text":"12"}

id: 6
event: text_delta
data: {"text":" hours"}

id: 7
event: text_delta
data: {"text":" before"}

id: 8
event: text_delta
data: {"text":" disconnect"}

id: 9
event: text_delta
data: {"text":"ing"}

id: 10
event: text_delta
data: {"text":"."}

id: 11
event: checking
data: {}

id: 12
event: citation
data: {"evidence_id":"Edfad9e3e","document_id":"01a23188-768d-750c-9b01-9d9a4ff82796","title":"vpn-access (all staff)","heading_path":"VPN access (all staff)","source_link":"vpn-access (all staff).md#offset=0-417","excerpt":"VPN access (all staff) Every employee connects to the office network through the company VPN. Install the VPN client from the self-service portal, then sign in with your work account. The VPN…"}

id: 13
event: usage
data: {"input_tokens":526,"output_tokens":42,"total_tokens":568}

id: 14
event: completion
data: {"decision":"answer","reason":null,"message":null,"policy_version":"1"}
```

The events always come in this order:

| Event | How many | What it holds |
|---|---|---|
| `metadata` | exactly 1, first | the protocol `version` (`"2"`) and the `request_id` |
| `text_delta` | any | a piece of the Answer's text; joined, the pieces are the text |
| `checking` | at most 1 | nothing: the model is done and the server is checking its reply |
| `citation` | any | one source of the Answer: Document, title, heading, link, excerpt |
| `usage` | at most 1 | the token counts of the model calls |
| `completion` or `error` | exactly 1, last | how the stream ended |

A client must follow four rules:

- **Check the version.** Stop at a `metadata` version you do not know.
- **Wait for the last event.** `completion` with `"decision":"answer"`
  keeps the text and the Citations. `completion` with `"decision":"abstain"`
  means the sources did not support an Answer: show its `message` instead
  of any streamed text. A stream that stops without `completion` or
  `error` was cut off; treat it as failed.
- **Replace the text on an error.** Text may have arrived before the
  failure. Show the error's `message` instead.
- **Retry only when the error says so.** `"retry":"caller"` means asking
  again may work; `"retry":"none"` means it will not.

A failure after the stream began cannot change the HTTP status, which is
already 200, so it arrives as the last event:

<!-- example: error-stream -->
```text
id: 0
event: metadata
data: {"version":"2","request_id":"6f1c2b8e-4d3a-4b5e-9c7d-2a1b3c4d5e6f"}

id: 1
event: error
data: {"code":"dependency_unavailable","message":"A required service is unavailable","retry":"caller"}
```

A failure before the stream began is an ordinary JSON error with its
status, such as 503 with `Retry-After`.

To cancel an Answer, close the connection. The server stops the model
within seconds and records the Question as cancelled. A stream cannot be
resumed: the event IDs exist to spot a gap, and the server ignores
`Last-Event-ID`. Asking again is a new Question, a new paid model call, and
a new audit record.

## OpenAI-compatible adapter

Tools that speak OpenAI's Chat Completions protocol, such as Open WebUI or
the `openai` Python client, use the base URL `$API/openai/v1` with the same
Keycloak token as the API key. Only the `user` role is needed.

```bash
TOKEN="$(make -s token WHO=alice)"
curl -s "$API/openai/v1/models" -H "Authorization: Bearer $TOKEN"
curl -s -X POST "$API/openai/v1/chat/completions" -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"model":"knowledge-base","messages":[{"role":"user","content":"How long does a VPN session last?"}]}'
```

The model list holds one virtual model, `knowledge-base`. The adapter is
not in `openapi.json`: it follows OpenAI's protocol, not the
native one. What it does not support:

- **Generation settings.** Only `model`, `messages`, `stream`,
  `stream_options.include_usage`, and `n: 1` are accepted. Any other
  parameter, such as `temperature`, `max_tokens`, or `tools`, answers 400
  `unsupported_parameter` with the parameter's name. It is never ignored
  silently.
- **System, developer, and tool messages.** Only `user` and `assistant`
  messages are accepted.
- **Large chats.** The body is capped at 1 MiB; a larger one answers 413.
- **Chat history.** The newest `user` message is the Question, 1 to 4,000
  characters. Earlier messages are checked for shape and size and then
  dropped: each request is answered on its own.
- **Structured Citations.** The Citations are a Markdown list headed
  "Sources" or "Джерела" at the end of the Answer's text. A program that
  needs them as data should use the native stream.
- **Streaming as you go.** With `"stream": true`, the text arrives only
  after the server has checked it, so the first words come later than on
  the native stream. The stream ends with `data: [DONE]`; a failure ends it
  with `data: {"error": {...}}` and no `[DONE]`.

Errors here have OpenAI's shape, `{"error": {"message", "type", "param",
"code"}}`. Token, role, rate-limit, and outage errors keep the native codes,
such as `unauthenticated` or `rate_limited`. A chat request the adapter
cannot translate has codes of its own: `unsupported_parameter`,
`unsupported_message_role`, `invalid_question`, and `invalid_request`, each
400, and `model_not_found`, 404. `param` names the field at fault. The
request ID travels in the `X-Request-ID` response header, because OpenAI's
body has no field for it:

```json
{"error":{"message":"This parameter is not supported","type":"invalid_request_error","param":"temperature","code":"unsupported_parameter"}}
```

## Known limits

- **No Conversations through the API yet.** `POST /v1/questions` answers a
  single Question and stores no Conversation. The routes that delete a
  Conversation or rate an Answer work, but no served route returns those
  IDs yet; the planned `GET /v1/conversations` routes will.
- **No request deduplication.** Without an `Idempotency-Key`, a client that
  repeats a Question after a timeout pays for two Answers.
- **Five-minute tokens.** The local realm issues short tokens and no
  token suitable for long scripts; get a new one per run.
- **Local only.** These steps use the development Keycloak and plain HTTP
  on `127.0.0.1`. A deployed service needs HTTPS and its own identity
  provider.

## Keeping the contract current

`openapi.json` is generated from the running app's routes and
committed. After changing a route, a request or response field, or an error,
run `make openapi` and commit the new file with the change. A test fails
while the committed file differs from what the app produces, so the diff of
`openapi.json` in review shows exactly how the contract moved.

The version in the document follows one rule. An added route, field, or
error code raises the minor number, `1.0.0` to `1.1.0`. A change that
breaks a working client, such as a removed field or a renamed code, needs a
new major version under a new path prefix, `/v2`, while `/v1` keeps
working.
````

**Перевірка.** `make docs-check` проходить. Прочитайте посібник один раз як сторонній: чи змогли б ви за ним самим викликати `GET /v1/sources`?

## Крок 7 — Перевірити контракт і посібник тестами

**Крок з програмуванням.** Створіть `tests/test_api_contract.py`.

**Простими словами.** Ці тести тримають файл і посібник чесними. Вони перевіряють, що файл OpenAPI у Git точно такий, який застосунок створює зараз, що кожен маршрут каже, що потрібен токен і які ролі можуть його викликати, і що файл не називає жодної машини. Потім вони читають посібник. Таблиця маршрутів має перелічувати кожен обслуговуваний маршрут рівно раз з його ролями. Кожен `curl` має називати справжній маршрут з дозволеним методом. А приклади потоків і тіло помилки мають бути такими, як їх створюють справжній читач і справжній код помилки.

| Група тестів | Падає, коли |
|---|---|
| Файл OpenAPI | застосунок змінився, а `make openapi` не запускали; версія і `/v1` не збігаються; маршрутові бракує схеми bearer, короткого опису чи ролей; публічний маршрут заявляє security; з'являється хост або адаптер |
| Таблиця посібника | обслуговуваного маршруту немає, він двічі, з хибними ролями, або в таблиці є маршрут, який не обслуговується |
| Запити посібника | шляху чи методу не існує, ID не є `$ЗМІННОЮ`, або URL стоїть поза командою `curl` |
| Приклади посібника | потік відповіді — не повний потік з відповіддю версії `"2"`; потік помилки — не версії `"2"` з `"retry":"caller"`; тіло помилки відрізняється від того, що надсилає сервіс |

`tests/test_api_contract.py`:

```python
"""The published API contract: the committed OpenAPI file and the API guide.

The OpenAPI file must be exactly what the app produces, so a change to a
route, a field, or an error shows up as a diff in review. The guide must
list every served route once with the roles that may call it, its example
requests must name real routes with a method they allow, and its example
streams and error body must be ones a client reads as the guide says.
"""

import json
import re
from pathlib import Path
from typing import Any

import pytest

from knowledge_service import api_routes
from knowledge_service.answering.events import AnswerEventReader, StreamOutcome
from knowledge_service.api_contract import OPENAPI_FILE, openapi_text
from knowledge_service.api_routes import (
    API_PREFIX,
    API_VERSION,
    BEARER,
    Route,
    documented,
    served_routes,
)
from knowledge_service.app import COMPATIBLE_PREFIX, not_authenticated_refusal
from knowledge_service.contracts import ErrorResponse
from knowledge_service.identity.context import AuthenticationError
from knowledge_service.roles import PERMISSIONS

ROOT = Path(__file__).resolve().parents[1]
GUIDE = ROOT / "docs/api/README.md"
COMMITTED = (ROOT / OPENAPI_FILE).read_bytes()
DOCUMENT: dict[str, Any] = json.loads(COMMITTED)
METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE")
# Any table row whose first cell is a method, however it is spaced or quoted.
TABLE_ROW = re.compile(r"^\|\s*`?([A-Z]+)`?\s*\|\s*`?(/[^`|\s]*)`?\s*\|([^|]*)\|")
# A request in an example, in any quoting: "$API/...", '$API/...', ${API}/...
EXAMPLE_URL = re.compile(r"""["']?\$\{?API\}?(/[^"'?\s]*)""")
METHOD_FLAG = re.compile(r"-X\s+([A-Z]+)")
BASH_BLOCK = re.compile(r"```bash\n(.*?)```", re.DOTALL)
COMPATIBLE_ROUTES = {
    ("GET", f"{COMPATIBLE_PREFIX}/models"),
    ("POST", f"{COMPATIBLE_PREFIX}/chat/completions"),
}


def guide() -> str:
    return GUIDE.read_text(encoding="utf-8")


def example(name: str) -> str:
    """The fenced block right after `<!-- example: name -->` in the guide."""
    lines = guide().splitlines()
    start = lines.index(f"<!-- example: {name} -->")
    assert lines[start + 1].startswith("```"), name
    end = lines.index("```", start + 2)
    return "\n".join(lines[start + 2 : end])


def events(text: str) -> list[tuple[str, dict[str, Any]]]:
    """Each event of an example stream as its name and data."""
    parsed: list[tuple[str, dict[str, Any]]] = []
    for block in text.split("\n\n"):
        _, name, data = block.split("\n")
        parsed.append(
            (name.removeprefix("event: "), json.loads(data.removeprefix("data: ")))
        )
    return parsed


def read_stream(text: str) -> AnswerEventReader:
    reader = AnswerEventReader()
    # A stream ends each event with a blank line; the fence drops the last.
    reader.feed(f"{text}\n\n".encode())
    return reader


def roles_cell(route: Route) -> str:
    return ", ".join(
        f"`{role}`"
        for role, operations in PERMISSIONS.items()
        if route.operation in operations
    )


def curl_commands() -> list[str]:
    """Every curl command in the guide's shell examples, continuations joined."""
    commands: list[str] = []
    for block in BASH_BLOCK.findall(guide()):
        joined = block.replace("\\\n", " ")
        commands += [line for line in joined.splitlines() if "curl " in line]
    return commands


def route_of(method: str, path: str) -> tuple[str, str] | None:
    """The route a request names; each `{param}` must be a `$VARIABLE`."""
    routes = [
        (verb.upper(), template)
        for template, item in DOCUMENT["paths"].items()
        for verb in item
    ]
    for verb, template in [*routes, *COMPATIBLE_ROUTES]:
        pattern = re.sub(r"\\\{[a-z_]+\\\}", r"\\$[A-Z_]+", re.escape(template))
        if verb == method and re.fullmatch(pattern, path):
            return verb, template
    return None


# --- The OpenAPI file ------------------------------------------------------------


def test_the_committed_openapi_file_is_what_the_app_produces() -> None:
    assert openapi_text().encode() == COMMITTED, "run `make openapi` and commit it"


def test_the_openapi_text_is_the_same_on_every_run() -> None:
    assert openapi_text() == openapi_text()


def test_the_contract_version_matches_the_path_prefix() -> None:
    major = API_VERSION.split(".")[0]

    assert re.fullmatch(r"\d+\.\d+\.\d+", API_VERSION)
    assert f"/v{major}" == API_PREFIX
    assert DOCUMENT["info"]["version"] == API_VERSION


def test_every_native_route_declares_the_bearer_scheme() -> None:
    schemes = DOCUMENT["components"]["securitySchemes"]

    assert schemes == {
        BEARER: {"type": "http", "scheme": "bearer", "bearerFormat": "JWT"}
    }
    for route in served_routes():
        operation = DOCUMENT["paths"][route.path][route.method.lower()]
        assert operation["security"] == [{BEARER: []}], route
        assert operation["summary"] == route.summary, route
        assert operation["description"].endswith(f": {roles_cell(route)}."), route


def test_no_route_outside_v1_declares_security() -> None:
    for path, item in DOCUMENT["paths"].items():
        if not path.startswith(f"{API_PREFIX}/"):
            for operation in item.values():
                assert "security" not in operation, path


def test_a_served_route_no_role_permits_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    route = served_routes()[0]
    nobody = {role: ops - {route.operation} for role, ops in PERMISSIONS.items()}
    monkeypatch.setattr(api_routes, "PERMISSIONS", nobody)

    with pytest.raises(ValueError, match="no role permits"):
        documented({"paths": {route.path: {route.method.lower(): {}}}})


def test_the_file_names_no_host_and_no_adapter_route() -> None:
    text = COMMITTED.decode()

    assert "servers" not in DOCUMENT
    for marker in ("localhost", "127.0.0.1", COMPATIBLE_PREFIX, "Bearer ey"):
        assert marker not in text, marker


# --- The guide ---------------------------------------------------------------------


def test_the_guide_lists_each_served_route_once_with_its_roles() -> None:
    rows = [
        (match[1], match[2], match[3].strip())
        for line in guide().splitlines()
        if (match := TABLE_ROW.match(line)) and match[1] in METHODS
    ]
    expected = [
        (route.method.value, route.path, roles_cell(route)) for route in served_routes()
    ]

    assert sorted(rows) == sorted(expected)


def test_every_example_request_names_a_route_and_a_method_it_allows() -> None:
    commands = curl_commands()
    named: set[tuple[str, str]] = set()

    assert len(commands) >= 10
    for command in commands:
        method = METHOD_FLAG.search(command)
        urls = EXAMPLE_URL.findall(command)
        assert len(urls) == 1, command
        route = route_of(method[1] if method else "GET", urls[0])
        assert route is not None, command
        named.add(route)
    assert named >= COMPATIBLE_ROUTES


def test_every_api_url_in_the_guide_is_inside_a_curl_command() -> None:
    in_commands = sum(len(EXAMPLE_URL.findall(line)) for line in curl_commands())
    in_blocks = sum(
        len(EXAMPLE_URL.findall(block)) for block in BASH_BLOCK.findall(guide())
    )

    assert in_blocks == in_commands


def test_the_example_answer_stream_is_one_a_client_reads_as_answered() -> None:
    text = example("answer-stream")
    answer = read_stream(text).close()

    assert answer.outcome is StreamOutcome.ANSWERED
    assert answer.text
    assert answer.citations
    assert events(text)[0][1]["version"] == "2"


def test_the_example_error_stream_is_a_version_2_retry_by_the_caller() -> None:
    text = example("error-stream")
    answer = read_stream(text).close()
    (_, metadata), (name, error) = events(text)

    assert answer.outcome is StreamOutcome.FAILED
    assert answer.error_code == "dependency_unavailable"
    assert metadata["version"] == "2"
    assert (name, error["retry"]) == ("error", "caller")


def test_the_example_error_body_is_what_the_service_sends() -> None:
    body = ErrorResponse.model_validate_json(example("error-body"))
    refusal = not_authenticated_refusal(AuthenticationError.NONE)

    assert (body.code, body.message) == (refusal.code, refusal.message)


@pytest.mark.parametrize("name", ["answer-stream", "error-stream", "error-body"])
def test_each_example_appears_once(name: str) -> None:
    assert guide().count(f"<!-- example: {name} -->") == 1
```

Три деталі:

- `COMMITTED` читається під час імпорту модуля, тож файл з Кроку 4 мусить існувати ще до того, як тест зможе завантажитися.
- `route_of` перетворює кожен `{param}` шаблону на `\$[A-Z_]+`, тож замість ID може стояти лише змінна shell.
- `test_a_served_route_no_role_permits_is_refused` підміняє `PERMISSIONS` усередині `api_routes` через `monkeypatch`, який повертає оригінал після тесту.

**Перевірка.** `uv run pytest tests/test_api_contract.py -q` дає `16 passed`.

## Крок 8 — Оновити документацію

**Без програмування на цьому кроці.** Два документи вказують на новий контракт, а одне речення в `docs/architecture.md` про посторінкове читання було хибним.

У `README.md`, у розділі «Navigation», після рядка про reference-project lessons додайте один пункт списку в тій самій формі, що й сусідні: текст «API guide and OpenAPI contract» з посиланням на `docs/api/README.md`. Тут його описано, а не показано, бо перевірка документації прочитала б посилання, написане в цьому уроці, як посилання з `docs/lessons/`.

У тому самому файлі, у блоці команд розробника, після `make open-webui-reset`:

```text
make openapi           Regenerate docs/api/openapi.json from the app
make token             Print a five-minute local access token (WHO=alice, bob, or carol)
```

У `docs/architecture.md` абзац про `api_routes` каже, що сторінка «never repeats or skips an item added in between». Списки йдуть від найновішого, тож елемент, доданий поки ви гортаєте, стає перед вашою першою сторінкою, і цей прохід його не покаже. Замініть:

```text
which names the last item of the page, so a page never repeats or skips
an item added in between, and checks every field of one that comes back.
```

на:

```text
which names the last item of the page, and checks every field of one that
comes back. Lists are newest first, so no item repeats and none that
existed at the first page is skipped; an item added while a client pages
sorts before that first page and shows on the next pass.
```

Наприкінці того самого абзацу замініть `native route or schema uses its field names (ADR 0004).` на:

```text
native route or schema uses its field names (ADR 0004). The routes check
tokens and roles inside their handlers, so FastAPI cannot see either;
`documented` adds them to the OpenAPI document the app serves: the bearer
scheme on every served route, the row's summary, and the roles that permit
its Operation. `API_VERSION` (`1.0.0`, its major number the one in `/v1`)
is the contract's version. `api_contract.openapi_text` writes the document
in one fixed spelling; `make openapi` saves it as `docs/api/openapi.json`,
which is committed, and a test fails while the file and the app differ.
The API guide, `docs/api/README.md`, is the consumer's view of the same
contract, and its route table and examples are tested against it.
```

**Перевірка.** `make docs-check` нічого не друкує і завершується з кодом 0.

## Крок 9 — Запустити приклади й перевірки, потім навмисно зламати

**Без програмування на цьому кроці**, окрім тимчасових змін, які ви скасуєте. Ви доводите, що посібник працює для споживача, а потім — що тести помічають, коли він перестає працювати.

**Пройдіть посібник як споживач.** З запущеним `make api` ідіть за `docs/api/README.md` згори, вставляючи команди лише з нього. Запишіть у файл доказів кожну команду і її статус: health, 401 без токена, приклад посторінкового читання і його другу сторінку, 422 від `?Limit=1`, один потік Question, `GET /openai/v1/models` і 400 `unsupported_parameter` від запиту чату з `"temperature":0.2`. Приклади з Sources створюють справжнє Source у вашій демо-базі: потім вимкніть його через `POST /v1/sources/$SOURCE_ID/disable`.

**Запустіть перевірки.**

```bash
make format-check
make lint
make typecheck
make test-unit
make docs-check
make openapi && git status --short docs/api/openapi.json
```

Очікувано: усе проходить, а останній рядок нічого не друкує, бо файл у Git уже актуальний.

**Зламайте навмисно.** Зробіть кожну зміну, виконайте `uv run pytest tests/test_api_contract.py -q`, запишіть, який тест упав, і скасуйте зміну:

| Зміна | Тест, що має впасти |
|---|---|
| В `api_routes.py` змініть короткий опис «Register a Source» на «Register a new Source» | `test_the_committed_openapi_file_is_what_the_app_produces` |
| У таблиці посібника змініть ролі `/v1/job-decisions` на `` `content-manager` `` | `test_the_guide_lists_each_served_route_once_with_its_roles` |
| Змініть `"$API/v1/job-decisions"` на `"$API/v1/sources/enable"` | `test_every_example_request_names_a_route_and_a_method_it_allows` |
| У потоці помилки змініть `"retry":"caller"` на `"retry":"service"` | `test_the_example_error_stream_is_a_version_2_retry_by_the_caller` |
| Збережіть `openapi.json` із закінченнями рядків Windows | `test_the_committed_openapi_file_is_what_the_app_produces` |

Після скасування `git diff --stat` має показувати лише зміни цього уроку, а файл тестів — знову проходити.

## Контрольний список завершення

- [ ] `/openapi.json` і `docs/api/openapi.json` кажуть версію `1.0.0` і показують схему bearer, короткий опис і ролі на кожному маршруті `/v1`.
- [ ] `make openapi` записує файл, і повторний запуск нічого не змінює.
- [ ] `make -s token WHO=bob` друкує лише токен; хибне ім'я завершується з кодом 2.
- [ ] `docs/api/README.md` охоплює локальний запуск, автентифікацію, маршрути зі стовпцем «Repeat», помилки, посторінкове читання, ліміти, Sources, потік Answer зі справжнім записаним прикладом, обмеження сумісного адаптера і відомі обмеження.
- [ ] `tests/test_api_contract.py` проходить, і кожна зміна з таблиці Кроку 9 ламає свій тест.
- [ ] `README.md` і `docs/architecture.md` оновлено, разом із реченням про посторінкове читання.
- [ ] Приклади посібника запущено проти локального API, а результати записано.
- [ ] Форматування, lint, типи, модульні тести й перевірка документації проходять.

Поділіться своїм diff або виводом помилок, і я їх перегляну.

## Питання для роздумів

1. Клієнт уже показав користувачеві половину Answer, коли потік закінчився подією `error`. Що клієнт має показати тепер і чому сервер не може виправити це іншим HTTP-статусом?
2. Ваш скрипт надіслав `POST /v1/sources/{source_id}/synchronizations`, не дочекався відповіді й надіслав ще раз. Між двома викликами Source вимкнули. Що відповідає кожен виклик і що дізнається скрипт?
3. Тест OpenAPI порівнює весь файл. Уявіть натомість тест, що перевіряв би лише «кожен маршрут має відповідь 200». Яку зміну з M09-T10 такий слабший тест пропустив би?
4. Приклади посібника перевіряють тести, а стовпець «Repeat» — звичайний текст. Для якого речення в цьому стовпці ви найбільше хотіли б тест і що б той тест робив?
5. Яке спостереження показало б, що зберігати `openapi.json` у Git було хибним рішенням? Наприклад, подумайте, як часто він змінювався б з причин, які жодному клієнтові не важливі.
