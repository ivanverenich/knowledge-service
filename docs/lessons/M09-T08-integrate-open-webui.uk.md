# M09-T08 — Підключити Open WebUI

Англійська версія: [M09-T08-integrate-open-webui.md](M09-T08-integrate-open-webui.md)

Завдання: [M09-T08 — Integrate Open WebUI](../curriculum/milestones/M09-product-interfaces/M09-T08-integrate-open-webui.md)

## Що ви зробите

Цей урок ставить перед сервісом справжній екран чату. Від M09-T04 до M09-T07 API навчився говорити протоколом OpenAI на `/openai/v1`, зі стримінгом і списком джерел. Але жодна програма ще ні разу не запускала API зі справжніми частинами, тож користуватися ним не міг ніхто. Тепер ви напишете єдиний модуль, що збирає справжній API, запустите Open WebUI у закріпленому контейнері й дасте користувачам входити через Keycloak і спілкуватися.

Цей урок містить програмування. Кроки 1–9 і крок 11 змінюють файли; кроки 10 і 12 лише запускають команди й коду не потребують.

Конкретний приклад готового уроку. Alice відкриває `http://localhost:3300`, натискає «Continue with Keycloak» і входить. Open WebUI показує одну модель, «Knowledge base». Вона питає «When does the release freeze start?». Відповідь приходить потоком:

````markdown
The release freeze starts every Thursday at 16:00 Kyiv time.

**Sources**

1. release\-freeze — Release freeze (` release-freeze.md#offset=0-326 `)
````

Bob ставить те саме питання й отримує «The documents do not contain enough to answer this.», бо сторінка про release freeze лише для групи engineering. Обидва чати пройшли через той самий Open WebUI. API розрізнив їх, бо кожен чат ніс Keycloak-токен свого користувача.

| Що просить завдання | Де це зроблено |
|---|---|
| Назвати інваріант, очікуваний збій і хто відповідає за повтори й авторизацію | Перед початком; крок 12 |
| Закріплений окремий контейнер Open WebUI | Крок 6 |
| Підключений лише через сумісний інтерфейс | Блоки 2 і 4; кроки 6 і 8 |
| Задокументовані налаштування адміна й мережеві імена | Блоки 3–5; кроки 10 і 11 |
| Нове локальне середовище знаходить модель і завершує стримінгову розмову з цитуваннями | Кроки 1–5 і 10 |
| Тести успіху, меж і типізованих збоїв або відмов | Кроки 3, 8 і 9 |
| Свідчення, перевірки, вартість і що спростувало б дизайн | Крок 12 |

Терміни, без яких урок не обійдеться:

- **Корінь композиції (composition root):** єдине місце в програмі, яке вибирає справжні частини й з'єднує їх. Скрізь інде код отримує свої частини як аргументи. Уявіть електрощиток: у кожній кімнаті є розетки, але лише щиток вирішує, який кабель живить яку розетку.
- **ASGI-сервер (ASGI server):** програма, що слухає порт і передає кожен HTTP-запит вебзастосунку на Python. FastAPI — це застосунок, uvicorn — сервер. Без сервера застосунок FastAPI ніколи нічого не відповість.
- **Вхід через OIDC (code flow):** браузер іде на сторінку входу Keycloak, користувач вводить там пароль, і Keycloak повертає браузер до застосунку з одноразовим кодом. Потім застосунок прямим запитом сервер-сервер обмінює код на токени. PKCE — це випадковий секрет, який застосунок надсилає разом із запитом, тож викрадений код сам по собі марний.
- **Токен доступу (access token):** підписана записка від Keycloak: «це alice, у групі `/engineering`, з роллю `user`, для API, дійсна 5 хвилин». API перевіряє підпис публічними ключами Keycloak.
- **Токен оновлення (refresh token):** довший токен, що дає застосунку новий токен доступу без повторного входу користувача.
- **Зворотний канал (back channel):** запити одного сервера до іншого, яких не бачить жоден браузер (наприклад, Open WebUI просить у Keycloak токени). **Прямий канал (front channel)** — те, що йде через браузер, як-от сторінка входу.
- **Мережеве ім'я Docker (Docker network name):** у Docker контейнери однієї мережі звертаються один до одного за іменем сервісу, наприклад `keycloak`. Усередині контейнера `localhost` означає сам цей контейнер, а не ваш Mac.

## Перед початком

Цей розділ пояснює кожне рішення, на яке спирається код уроку. Кожен блок показує реальний випадок у цьому проєкті, що ламається без рішення, простий факт під ним і виправлення. Кроки розраховують, що ви його прочитали.

### 1. Поки що ніхто не може спілкуватися: жодна програма не збирає справжній API

Функція `create_app` в `app.py` збирає HTTP-застосунок. Кожна потрібна їй частина, наприклад хто викликає або як відповісти на Question, приходить аргументом. Усі тести передають підробки. Але пошукайте в коді: жоден файл у `src/` не викликає `create_app` зі справжніми частинами, і в проєкті немає сервера, який би його запустив.

Що станеться сьогодні, якщо Open WebUI попросить список моделей:

| Момент | Open WebUI | API | Що бачить користувач |
|---|---|---|---|
| 10:00:00 | Надсилає `GET /openai/v1/models` з токеном alice | Процесу API немає: порт 8000 ніхто не слухає | «Немає моделей» |
| Те саме, якби хтось написав `create_app()` без аргументів і запустив | Надсилає той самий запит | `authenticator` дорівнює `None`, тож кожна перевірка того, хто викликає, відповідає 503 | Моделей так само немає |

Прихований факт: `create_app` ніколи сам не вибирає реалізації. Це робить його зручним для тестів, але означає, що хтось має один раз написати код, який таки вибирає. Цей код і є коренем композиції.

Наскільки це погано: увесь адаптер M09 і кожен нативний маршрут недосяжні поза тестами. Головна перевірка уроку, «нове локальне середовище завершує стримінгову розмову з цитуваннями», пройти не може.

Виправлення, було і стало:

```python
# Was: only tests build the app, always with fakes.
app = create_app(streamer=streamer(FakeModel()), authenticator=AsAlice())
```

```python
# Became: one module builds it from configuration, for uvicorn to serve.
app = create_service()  # uvicorn --factory knowledge_service.service:create_service
```

`create_service` читає `Settings`, створює справжні частини (перевірку OIDC для Keycloak, середовище PostgreSQL, моделі OpenAI для відповідей і ембедингів, журнал аудиту), передає їх у `create_app` і закриває їх під час зупинки. Без видавця (issuer) або ключа моделі він відмовляється стартувати, тож напівналаштований API ніколи не працює, вічно відповідаючи 503.

Як зі щитком вище: кімнати (модулі) мали розетки ще з M01. Сьогодні ви ставите щиток.

### 2. Чий токен доходить до API

Open WebUI говорить із нашим API через «підключення OpenAI» (OpenAI connection): базову адресу плюс спосіб автентифікації. За замовчуванням підключення має один API-ключ, і Open WebUI надсилає його як `Authorization: Bearer <key>` у кожному запиті, хоч би хто писав у чат.

Що сталося б зі спільним ключем:

| Момент | Alice в Open WebUI | Bob в Open WebUI | Що бачить API |
|---|---|---|---|
| 10:00 | Питає про release freeze | | `Bearer <shared key>`: один викликач для всіх |
| 10:01 | | Питає те саме | Той самий викликач. Або обидва читають сторінку engineering, або ніхто |

Прихований факт: що людині можна читати, API вирішує лише з токена в цьому запиті (M07). Якщо Open WebUI надсилає ті самі облікові дані за всіх, API не відрізнить alice від bob. Контроль доступу для кожного користувача тихо перетвориться на «все, що можна цьому ключу».

Наскільки це погано тут: наш API приймає лише токени Keycloak, тож статичний ключ просто відкинуть. Але спокусливий обхід, довгоживучий токен одного «службового» користувача, показав би кожному документи цього користувача. Саме такий витік між користувачами модель загроз ставить на перше місце.

Виправлення: в Open WebUI v0.13.5 у підключення є параметр `auth_type`. Зі значенням `system_oauth` він надсилає власний токен доступу Keycloak того, хто увійшов. Токени кожного користувача він тримає у своїй базі, зашифровані `WEBUI_SECRET_KEY`, і оновлює токен доступу до того, як скінчаться його 5 хвилин.

```yaml
# Was (Open WebUI's default): one key for every user
OPENAI_API_KEYS: "sk-..."
```

```yaml
# Became: each request carries the signed-in user's own token
OPENAI_API_KEYS: ""
OPENAI_API_CONFIGS: '{"0": {"enable": true, "auth_type": "system_oauth"}}'
```

Прототип перевірив це насправді. Alice увійшла о 10:39:23 і поставила друге питання о 10:46. Рядок її збереженої сесії оновився через 6,5 хвилини після входу, тобто Open WebUI оновив токен. Наш API, що відкидає прострочені токени, відповів як зазвичай.

Аналогія: спільний ключ — це майстер-ключ готелю, а `system_oauth` — власна картка кожного гостя. Двері (API) розрізняють гостей лише за картками.

### 3. Один Keycloak, дві адреси

Keycloak працює у своєму контейнері й опублікований на вашому Mac як `http://localhost:8180`. Кожен токен каже `"iss": "http://localhost:8180/realms/knowledge-service"`, і API перевіряє саме цього видавця. Open WebUI працює в іншому контейнері й теж мусить говорити з Keycloak.

Що відбувається під час входу без виправлення:

| Момент | Браузер | Контейнер Open WebUI | Keycloak |
|---|---|---|---|
| 1 | Натискає «Continue with Keycloak» | Читає документ виявлення (discovery) Keycloak з адресами входу, токенів і ключів | Відповідає: кожна адреса починається з `http://localhost:8180` |
| 2 | Іде на сторінку входу `localhost:8180` і входить: працює, це порт Mac | | Повертає браузер із кодом |
| 3 | | Звертається до адреси токенів `http://localhost:8180/...`, щоб обміняти код | Запит не доходить: у контейнері `localhost` — це сам Open WebUI |
| 4 | Бачить помилку входу | | |

Прихований факт: `localhost` означає «ця машина», а кожен контейнер — окрема машина. Браузеру й контейнеру Open WebUI потрібні різні адреси того самого Keycloak, але токени мусять і далі називати одного видавця.

Наскільки це погано: жоден користувач ніколи не увійде. M07-T02 записав це як відому прогалину для цього уроку.

Виправлення має дві частини. Open WebUI приєднується до мережі Docker, де живе Keycloak, `knowledge-service-keycloak_default`, і там Keycloak відповідає як `http://keycloak:8080`. А Keycloak отримує ще одне налаштування, `KC_HOSTNAME_BACKCHANNEL_DYNAMIC: "true"`. Через нього адреси для запитів сервер-сервер (токени, ключі, дані користувача) беруть ту адресу, якою скористався викликач, а сторінка входу й видавець лишаються на `localhost:8180`. Документ виявлення, прочитаний у прототипі з обох боків:

```text
Read inside Docker (http://keycloak:8080):
  issuer                  http://localhost:8180/realms/knowledge-service
  authorization_endpoint  http://localhost:8180/realms/knowledge-service/protocol/openid-connect/auth
  token_endpoint          http://keycloak:8080/realms/knowledge-service/protocol/openid-connect/token
  jwks_uri                http://keycloak:8080/realms/knowledge-service/protocol/openid-connect/certs

Read on your Mac (http://localhost:8180):
  issuer                  http://localhost:8180/realms/knowledge-service
  token_endpoint          http://localhost:8180/realms/knowledge-service/protocol/openid-connect/token
  jwks_uri                http://localhost:8180/realms/knowledge-service/protocol/openid-connect/certs
```

| Хто звертається | Яку адресу використовує | Чому |
|---|---|---|
| Браузер до Open WebUI | `http://localhost:3300` | Єдина адреса повернення (redirect URI) realm |
| Браузер до Keycloak | `http://localhost:8180` | Видавець і сторінка входу |
| Open WebUI до Keycloak | `http://keycloak:8080` | Зворотний канал усередині Docker |
| Open WebUI до API | `http://host.docker.internal:8000/openai/v1` | API працює на вашому Mac; так Docker Desktop називає Mac |
| API до Keycloak | `http://localhost:8180` | API працює на Mac, тож `localhost` підходить |

Аналогія: офісна будівля з парадним входом для відвідувачів і вантажною рампою для доставок. Обидва ведуть до тієї самої компанії, і назва компанії на кожному листі однакова.

### 4. Open WebUI додає власні інструменти, а адаптер їх відкидає

Від M09-T05 адаптер приймає лише `model`, `messages`, `stream` і `n`. Усе інше відкидається з 400 `unsupported_parameter` і назвою поля. Це навмисно: мовчки проігнорувати параметр, як-от `temperature`, означало б удавати, що він спрацював.

Що сталося в прототипі для чату, запущеного з екрана:

| Момент | Open WebUI | API |
|---|---|---|
| 1 | Alice надсилає повідомлення у збереженому чаті | |
| 2 | Збирає запит до API й додає `tools`: 24 власні функції (`search_notes`, `create_calendar_event`, `view_chat`, ...) | |
| 3 | | Відкидає: `{"error": {"param": "tools", "code": "unsupported_parameter", ...}}` |
| 4 | Показує в чаті «This parameter is not supported» | |

Прихований факт: Open WebUI v0.13.5 пропонує моделі «вбудовані інструменти» (builtin tools) у кожному збереженому чаті, якщо Capabilities моделі не кажуть інакше. Простий тест через `curl` цього не покаже: таке буває лише для чату, який Open WebUI зберіг. Перемикач живе в базі Open WebUI (`meta.capabilities.builtin_tools` моделі), а не в змінній середовища.

Наскільки це погано: кожен чат з екрана падає, а кожен тест на рівні API проходить.

Виправлення — налаштування адміна, а не код. Адмін Open WebUI один раз відкриває налаштування моделі й знімає всі Capabilities, які v0.13.5 показує в розділі «Features», передусім «Builtin Tools». Перехоплено в прототипі до і після (текст повідомлення замінено його довжиною):

```text
Before: {"stream": true, "model": "knowledge-base", "messages": [...], "tools": [24 functions]}
After:  {"stream": true, "model": "knowledge-base", "messages": [{"role": "user", "content": "<35 chars>"}]}
```

Адаптер ми не послаблюємо. Прийняти `tools` означало б сказати Open WebUI, що наша модель уміє їх викликати, а це неправда.

### 5. Користувач не бачить моделі, доки адмін не зробить її публічною

Перший чат прототипу від імені alice відповів «Model not found». Її список моделей був `{"data": []}`, а в carol показувалася «Knowledge base».

Прихований факт: в Open WebUI власні дозволи, окремі від наших. Перший обліковий запис, який він створює, стає його адміном; carol увійшла першою. Модель, що прийшла з підключення, бачать лише адміни Open WebUI, доки адмін не встановить їй Visibility «Public».

Виправлення, теж налаштування адміна: спершу увійдіть як carol, потім в Admin Panel, Settings, Models, «Knowledge base» встановіть Visibility «Public». Це лише дає alice *вибрати* модель. Що їй можна *читати*, і далі вирішує наш API за її токеном.

### 6. Open WebUI ставив би моделі питання, яких ніхто не вводив

За замовчуванням Open WebUI після відповіді робить додаткові виклики моделі: назву чату, теги, пропозиції наступних питань і пошукові запити. Для нашого API кожен із них — справжнє Question: виклик ембединга, виклик моделі, перевірка підтримки й подія аудиту.

Що сталося б із типовими налаштуваннями: одне повідомлення користувача, потім запит на коротку назву чату, потім на теги, потім на пропозиції наступних питань. Кожен приходить до API як ще одне Question, тож одне повідомлення могло б коштувати чотири платні Questions. Прототип ніколи не працював із типовими налаштуваннями: вимкнув їх від початку.

Виправлення: шість налаштувань у файлі Compose вимикають ці виклики (`ENABLE_TITLE_GENERATION` і його родичі). Прототип нарахував рівно два запити до `/openai/v1/chat/completions` на чат із двох ходів. Назва чату — це просто перше питання.

### 7. Адмін Open WebUI міг читати Answers усіх

Це знайшов змагальний огляд (adversarial review) прототипу, і це найсерйозніше. Open WebUI зберігає кожен чат, а чат містить Answers, які містять текст Documents.

Що сталося з типовими налаштуваннями Open WebUI:

| Момент | Alice | Carol (адмін Open WebUI, не в `/engineering`) | Що бачить API |
|---|---|---|---|
| 1 | Питає про release freeze; отримує Answer із цитуванням | | Одна подія `question.asked` для alice, дозволено |
| 2, пізніше | | Викликає `GET /api/v1/chats/list/user/<alice's id>`, потім відкриває чат: 200 | Нічого: API ніхто не питає |
| 3 | | Читає «The release freeze starts every Thursday at 16:00 Kyiv time» | |

Прихований факт: API перевіряє доступи тоді, коли Answer *створюється*. Копія цієї Answer, збережена деінде, лежить поза всіма перевірками, які ми збудували. Типові налаштування Open WebUI дозволяють його адміну читати й експортувати чати всіх користувачів, а будь-якому користувачу — ділитися чатом за посиланням.

Наскільки це погано: carol прочитала текст, який її доступи забороняють, без жодного виклику API й без події аудиту. Це той самий витік між користувачами, що в блоці 2, тільки через бічні двері. А перша чернетка моделі загроз навіть стверджувала протилежне.

Виправлення у файлі Compose:

```yaml
      ENABLE_ADMIN_CHAT_ACCESS: "false"
      ENABLE_ADMIN_EXPORT: "false"
      USER_PERMISSIONS_CHAT_SHARE: "false"
      USER_PERMISSIONS_CHAT_EXPORT: "false"
      ENABLE_COMMUNITY_SHARING: "false"
```

Перевірено в прототипі після виправлення: коли carol переглядає список чатів alice, читає один із них або експортує все, вона отримує 401. Alice, намагаючись поділитися чатом, отримує 401. Alice і далі може завантажити власні чати, і це нормально: вони її.

Аналогія: касир банку перевіряє ваш паспорт, перш ніж видати виписку. Ніхто не має тримати її копії в шухляді, яку може відкрити керівник відділення.

### 8. Documents поки ніхто не перетворює на вектори

Воркер (M08-T10) синхронізує Sources і зберігає Chunks, але жоден шлях у коді не дає цим Chunks векторів. Векторний пошук за відповідями дивиться лише на Chunks із вектором від поточної моделі ембедингів. Тож свіжа база відповідає на кожне Question «I could not find documents».

Виправлення для цього уроку: маленький скрипт наповнення (seed script) для демокорпусу. Він реєструє дві локальні Sources, синхронізує їх, створює простір ембедингів (embedding space) і перетворює кожен Document на вектори через `publish_document_embeddings`. Перша тека публічна; друга відкрита групі `/engineering` через `principal-directory.json`. Ембединги цих двох коротких файлів коштують частку цента. Повторний запуск нічого не змінює й нічого не надсилає.

### 9. Дрібніші знахідки

- **Логи.** Логери uvicorn не передають свої рядки кореневому логеру, тож його рядки доступу оминали фільтр телеметрії й друкувалися як є. Тепер `create_service` викликає `configure_telemetry` і спрямовує логери uvicorn через нього. Модель загроз просила саме цього від першої справжньої точки входу.
- **Порт 3300, а не 3000.** Сам Open WebUI типово працює на порту 3000, але на вашому Mac цей порт тримає dev-сервер Next.js, і слухає він також IPv6. Docker усе одно міг би зайняти `127.0.0.1:3000`, проте браузер перетворює `localhost` на `::1` і потрапляє в Next.js. Тому Open WebUI опубліковано на `127.0.0.1:3300`, а адреса повернення realm, його web origin та адреса виходу переїжджають разом із ним на `http://localhost:3300` (крок 4). Порт 3000 тепер слугує тим «іншим портом», який тест перенаправлень Keycloak має відхилити.
- **API вимкнено.** Open WebUI і далі показує модель зі свого кешу, а чат пише «Model '' was not found». Це збиває з пантелику, але нічого не вигадано.
- **«I could not produce an answer right now.»** Bob якось отримав це замість звичайної відмови відповідати. Логи показали `defect: cited_abstention`: модель відмовилася відповідати, але все одно процитувала джерело, і перевірки M06 відкидають таку відповідь як невалідну. Це поведінка M06, тут її не змінено.
- **Linux.** `host.docker.internal` досягає API, прив'язаного до 127.0.0.1, лише в Docker Desktop. На Linux API знадобилася б інша адреса прив'язки.
- **`&#40;` у списку джерел.** M09-T07 писав дужки назви як символьні посилання, які парсер CommonMark розкодовує. Open WebUI — ні: перший чат показав `vpn-access &#40;all staff&#41;`. «Крок 9, продовження» пише їх голими так, що вони й далі не відкривають ні посилання, ні формули.
- **`--no-access-log` повернувся.** uvicorn вимикає логер доступу, забираючи його обробники й передачу вгору; перенаправлення в телеметрію знову вмикало журнал доступу рядками `[redacted]`. Тепер `create_service` не чіпає логер, вимкнений у такий спосіб (крок 2).

## Крок 1 — Налаштування видавця й сервер для API

**Крок із програмуванням.**

**Простими словами:** API має знати, якому Keycloak довіряти, і йому потрібна програма, що обслуговує його на порту. Цей крок додає три налаштування й сервер uvicorn. Поки нічого не запускається.

| Що | Значення | Чому |
|---|---|---|
| `oidc_issuer` | за замовчуванням немає; `make api` передає `http://localhost:8180/realms/knowledge-service` | Токен від будь-якого іншого видавця відкидається |
| `oidc_audience` | `knowledge-service-api` | Аудиторія, яку маппер realm кладе в токени |
| `oidc_trusted_clients` | `{"open-webui"}` | `azp` токена: клієнт, що його попросив |
| `uvicorn>=0.55.0,<1` | нова залежність для роботи | ASGI-сервер |

Додайте залежність (це оновить `pyproject.toml` і `uv.lock`):

```text
uv add "uvicorn>=0.55.0,<1"
```

У `src/knowledge_service/settings.py`, під `compatible_model_name`, додайте:

```python
    # The identity provider whose access tokens the API accepts
    # (`identity.oidc`); `service.create_service` refuses to start without it.
    oidc_issuer: str | None = None
    oidc_audience: str = "knowledge-service-api"
    # The clients (the token's `azp`) allowed to call on a User's behalf.
    oidc_trusted_clients: frozenset[str] = frozenset({"open-webui"})
```

Перевірка: `uv run python -c "import uvicorn; print(uvicorn.__version__)"` друкує `0.55.0` або новіше, а `uv run pytest tests/test_settings.py -q` і далі проходить.

## Крок 2 — Корінь композиції

**Крок із програмуванням.**

**Простими словами:** Цей файл і є запущеним сервісом. Він читає конфігурацію, створює справжній пул бази, перевірку Keycloak і клієнтів OpenAI та передає їх наявному застосунку. Коли процес зупиняється, він їх закриває. Якщо бракує видавця або ключа моделі, він відмовляється стартувати з повідомленням, яке називає відсутнє налаштування.

| Частина | Що це | Чому саме вона |
|---|---|---|
| `configure_telemetry` + `SERVER_LOGGERS` | Кожен рядок логу, зокрема від uvicorn, іде через JSON-обробник із приховуванням | Блок 9; вимога моделі загроз |
| `OidcVerifier` + `Authenticator` | Перевіряє кожен bearer-токен ключами налаштованого видавця | M07; ключі завантажує під час першого використання |
| `VectorEvidenceSource` з `OpenAIEmbeddingModel` | Шукає Evidence тією самою моделлю, якою скрипт наповнення робив ембединги | Вектори двох моделей ніколи не змішуються |
| `OpenAIAnswerModel` | Передає Answer потоком | M06 |
| `PolicyFinisher(ModelSupportJudge(...))` | Перевіряє кожне твердження за процитованими Evidence тією самою моделлю | Справжня модель переформульовує; суддя за збігом слів відкинув би більшість справжніх Answers |
| `ANSWER_POLICY` | Без порогу reranker; кожне твердження має мати підтримку | Reranker не підключено, тож немає відкаліброваної оцінки для судження |
| `CurrentCitations`, `DatabaseAuditTrail` | Повторна перевірка цитувань як читач; одна подія аудиту на Question | M06-T09, M07-T14 |
| `database_ready` | `SELECT 1` за дві секунди для `/health/ready` | Готовність, що каже правду |
| `lifespan` | Закриває клієнта OpenAI, HTTP-клієнта й пул | Жодних загублених з'єднань після перезапуску |

Під час виклику `create_service` нічого не з'єднується. Пул, HTTP-клієнт і клієнт OpenAI відкривають з'єднання під час першого використання. Тож процес стартує, навіть коли PostgreSQL лежить, і `/health/ready` про це каже.

Створіть `src/knowledge_service/service.py`:

```python
"""The running service: the HTTP application built from configuration.

`create_service` is the composition root. It is the only code that picks
the real implementations: the OIDC verifier, PostgreSQL, the OpenAI
answer and embedding models. Everything else receives them through
`create_app`. Serve it with
`uvicorn --factory knowledge_service.service:create_service`.
"""

import asyncio
import contextlib
import logging
from collections.abc import AsyncGenerator

import httpx
import sqlalchemy as sa
from fastapi import FastAPI
from openai import AsyncOpenAI

from knowledge_service.answering.abstention import AbstentionPolicy
from knowledge_service.answering.audit_trail import DatabaseAuditTrail
from knowledge_service.answering.conversation_store import DatabaseConversationStore
from knowledge_service.answering.current_citations import CurrentCitations
from knowledge_service.answering.openai_answering import (
    AnswerSettings,
    OpenAIAnswerModel,
)
from knowledge_service.answering.streaming import AnswerStreamer, PolicyFinisher
from knowledge_service.answering.support import ModelSupportJudge
from knowledge_service.answering.vector_evidence import VectorEvidenceSource
from knowledge_service.app import create_app
from knowledge_service.database import DatabaseRuntime, create_database_runtime
from knowledge_service.embeddings.openai_adapter import (
    OpenAIEmbeddingModel,
    OpenAIEmbeddingSettings,
)
from knowledge_service.identity.context import Authenticator, ContextPolicy
from knowledge_service.identity.oidc import OidcVerifier
from knowledge_service.job_decisions import DatabaseJobDecisions
from knowledge_service.job_reporting import DatabaseJobReports
from knowledge_service.settings import Settings
from knowledge_service.source_administration import DatabaseSourceAdministration
from knowledge_service.synchronization_administration import (
    DatabaseSynchronizations,
)
from knowledge_service.telemetry import configure_telemetry

logger = logging.getLogger(__name__)

# Every claim of an Answer must be supported by its cited Evidence.
ANSWER_POLICY = AbstentionPolicy(
    reranker=None, min_top_score=None, min_supported_share=1.0
)
READINESS_TIMEOUT_SECONDS = 2.0
# uvicorn's loggers keep their own handlers and do not propagate, so their
# lines would skip the telemetry filter.
SERVER_LOGGERS = ("uvicorn", "uvicorn.error", "uvicorn.access")


class ServiceConfigurationError(RuntimeError):
    """The service cannot start with this configuration."""


def create_service(settings: Settings | None = None) -> FastAPI:
    """The application with its real dependencies, closed on shutdown.

    Nothing here connects yet: the database pool, the HTTP client, and the
    OpenAI client open their connections on first use, so the process
    starts even while a dependency is down, and `/health/ready` says so.
    """
    settings = settings or Settings()
    configure_telemetry(settings)
    for name in SERVER_LOGGERS:
        server_logger = logging.getLogger(name)
        # Silenced on purpose, as `--no-access-log` does: keep it silent.
        if not server_logger.handlers and not server_logger.propagate:
            continue
        server_logger.handlers.clear()
        server_logger.propagate = True
    if settings.oidc_issuer is None:
        raise ServiceConfigurationError("KNOWLEDGE_SERVICE_OIDC_ISSUER is required")
    if settings.model_api_key is None:
        raise ServiceConfigurationError("KNOWLEDGE_SERVICE_MODEL_API_KEY is required")
    runtime = create_database_runtime(settings)
    identity_http = httpx.AsyncClient(trust_env=False)
    openai = AsyncOpenAI(api_key=settings.model_api_key.get_secret_value())
    answer_settings = AnswerSettings()
    embedding_settings = OpenAIEmbeddingSettings()
    answer_model = OpenAIAnswerModel(openai, answer_settings)

    streamer = AnswerStreamer(
        VectorEvidenceSource(
            runtime,
            OpenAIEmbeddingModel(openai, embedding_settings),
            embed_timeout_seconds=embedding_settings.embedding_timeout_seconds,
        ),
        answer_model,
        PolicyFinisher(
            ModelSupportJudge(answer_model),
            ANSWER_POLICY,
            timeout_seconds=answer_settings.timeout_seconds,
        ),
        ANSWER_POLICY,
        answer_settings.budget,
        citations=CurrentCitations(runtime),
        audit=DatabaseAuditTrail(runtime),
        timeout_seconds=answer_settings.timeout_seconds,
    )
    authenticator = Authenticator(
        OidcVerifier(settings.oidc_issuer, settings.oidc_audience, identity_http),
        ContextPolicy(trusted_clients=settings.oidc_trusted_clients),
    )
    app = create_app(
        readiness_check=lambda: database_ready(runtime),
        streamer=streamer,
        authenticator=authenticator,
        conversations=DatabaseConversationStore(runtime),
        job_reports=DatabaseJobReports(runtime),
        job_decisions=DatabaseJobDecisions(runtime),
        sources=DatabaseSourceAdministration(runtime),
        synchronizations=DatabaseSynchronizations(runtime),
        compatible_model=settings.compatible_model(),
    )

    @contextlib.asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncGenerator[None]:
        try:
            yield
        finally:
            await openai.close()
            await identity_http.aclose()
            await runtime.dispose()

    app.router.lifespan_context = lifespan
    return app


async def database_ready(runtime: DatabaseRuntime) -> bool:
    """Whether PostgreSQL answers a trivial query within two seconds."""
    try:
        async with asyncio.timeout(READINESS_TIMEOUT_SECONDS):
            async with runtime.transaction() as connection:
                await connection.execute(sa.text("SELECT 1"))
    except Exception as error:
        logger.warning("database not ready: %s", type(error).__name__)
        return False
    return True
```

Перевірка: `uv run python -c "from knowledge_service.service import create_service"` нічого не друкує й завершується з кодом 0.

## Крок 3 — Юніт-тести кореня композиції

**Крок із програмуванням.**

**Простими словами:** Ці тести запускають сервіс з адресами, де ніхто не слухає. Вони доводять, що він відкидає неповну конфігурацію, що справжню перевірку токенів підключено (відсутній токен дає 401, а не 503), що токен перевіряється в налаштованого Keycloak, що готовність повідомляє про мертву базу і що рядки логу uvicorn ідуть через телеметрію.

| Тест | Що доводить |
|---|---|
| `test_the_service_refuses_to_start_without_an_issuer` / `..._model_key` | Жодного напівналаштованого API |
| `test_a_request_without_a_token_is_refused_not_unavailable` | Автентифікатор підключено: сам `create_app()` сказав би 503 |
| `test_a_token_is_checked_against_the_configured_issuer` | Перевірка мусить завантажити ключі видавця; коли видавець лежить, відповідь 503, а не вигаданий викликач |
| `test_readiness_reports_a_database_that_does_not_answer` | `/health/ready` чесний |
| `test_the_servers_own_log_lines_go_through_telemetry` | Логери uvicorn втрачають власні обробники й передають рядки вгору |
| `test_a_server_logger_silenced_on_purpose_stays_silent` | `--no-access-log` діє й далі: логер без обробників і без передачі вгору лишається як є |

`--no-access-log` в uvicorn вимикає логер доступу так: забирає його обробники й передачу вгору. Якби `create_service` перенаправив і цей логер, журнал доступу ввімкнувся б знову, бо uvicorn пише рядок доступу, щойно в логера є хоч якийсь обробник, зокрема в батьківських. Тому `create_service` пропускає логер, вимкнений у такий спосіб.

Фікстура `restore_logging` після кожного тесту повертає налаштування логування всього процесу, бо `create_service` їх змінює.

Створіть `tests/test_service.py`:

```python
"""The composition root: it refuses half a configuration and wires real parts."""

import base64
import json
import logging
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr

from knowledge_service.service import (
    SERVER_LOGGERS,
    ServiceConfigurationError,
    create_service,
)
from knowledge_service.settings import Settings
from knowledge_service.telemetry import TelemetryHandler, remove_telemetry

# Port 1 on the loopback: nothing listens, so every connection fails at once.
UNREACHABLE_DATABASE = "postgresql+psycopg://nobody:nothing@127.0.0.1:1/none"
UNREACHABLE_ISSUER = "http://127.0.0.1:1/realms/none"


@pytest.fixture(autouse=True)
def restore_logging() -> Iterator[None]:
    """`create_service` changes process-wide logging; put it back."""
    saved = {
        name: (logging.getLogger(name).handlers[:], logging.getLogger(name).propagate)
        for name in SERVER_LOGGERS
    }
    yield
    for handler in list(logging.getLogger().handlers):
        if isinstance(handler, TelemetryHandler):
            remove_telemetry(handler)
    for name, (handlers, propagate) in saved.items():
        logging.getLogger(name).handlers[:] = handlers
        logging.getLogger(name).propagate = propagate


def settings(**changes: Any) -> Settings:
    values: dict[str, Any] = {
        "database_url": SecretStr(UNREACHABLE_DATABASE),
        "model_api_key": SecretStr("not-a-real-key"),
        "oidc_issuer": UNREACHABLE_ISSUER,
        "database_connect_timeout_seconds": 1,
    }
    values.update(changes)
    return Settings(**values)


def unsigned_token() -> str:
    """A token that asks for RS256 and a key, so the verifier must fetch keys."""

    def part(value: dict[str, object]) -> str:
        raw = json.dumps(value).encode()
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

    return ".".join(
        [part({"alg": "RS256", "kid": "any", "typ": "JWT"}), part({}), "c2ln"]
    )


async def get(app: FastAPI, path: str, **headers: str) -> httpx.Response:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.get(path, headers=headers)


def test_the_service_refuses_to_start_without_an_issuer() -> None:
    with pytest.raises(ServiceConfigurationError, match="OIDC_ISSUER"):
        create_service(settings(oidc_issuer=None))


def test_the_service_refuses_to_start_without_a_model_key() -> None:
    with pytest.raises(ServiceConfigurationError, match="MODEL_API_KEY"):
        create_service(settings(model_api_key=None))


async def test_a_request_without_a_token_is_refused_not_unavailable() -> None:
    # `create_app()` alone answers 503: no authenticator. 401 means the
    # service wired one.
    response = await get(create_service(settings()), "/openai/v1/models")

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthenticated"


async def test_a_token_is_checked_against_the_configured_issuer() -> None:
    # The verifier has to fetch the issuer's keys; the issuer is down, so
    # the answer is "try again later", never a caller made up without them.
    response = await get(
        create_service(settings()),
        "/openai/v1/models",
        Authorization=f"Bearer {unsigned_token()}",
    )

    assert response.status_code == 503
    assert "data" not in response.json()


async def test_readiness_reports_a_database_that_does_not_answer() -> None:
    response = await get(create_service(settings()), "/health/ready")

    assert response.status_code == 503
    assert response.json() == {"status": "not_ready"}


def test_the_servers_own_log_lines_go_through_telemetry() -> None:
    access = logging.getLogger("uvicorn.access")
    access.addHandler(logging.StreamHandler())
    access.propagate = False

    create_service(settings())

    assert access.handlers == []
    assert access.propagate
    assert any(isinstance(h, TelemetryHandler) for h in logging.getLogger().handlers)


def test_a_server_logger_silenced_on_purpose_stays_silent() -> None:
    # `uvicorn --no-access-log` leaves the access logger with no handlers
    # and no propagation; re-routing it would turn the access log back on.
    access = logging.getLogger("uvicorn.access")
    access.handlers.clear()
    access.propagate = False

    create_service(settings())

    assert not access.hasHandlers()
```

Перевірка: `uv run pytest tests/test_service.py -q` дає `7 passed`.

## Крок 4 — Зворотний канал Keycloak

**Крок із програмуванням** (файл конфігурації).

**Простими словами:** Один рядок дає контейнеру Open WebUI досягти Keycloak за його іменем у Docker, а браузери й токени лишаються на `localhost:8180` (блок 3). А єдиний клієнт realm переносить свої браузерні адреси на порт 3300, де слухатиме Open WebUI (блок 9).

У `deploy/keycloak/compose.yaml`, під `KC_HOSTNAME`, додайте:

```yaml
      # Server-to-server endpoints (token, keys, user info) answer on the
      # address the caller used, so Open WebUI's container can reach them
      # as http://keycloak:8080 while browsers and the issuer keep
      # http://localhost:8180 (M09-T08).
      KC_HOSTNAME_BACKCHANNEL_DYNAMIC: "true"
```

У `deploy/keycloak/knowledge-service-realm.json`, у клієнті `open-webui`, замініть порт 3000 на 3300 у трьох місцях: `redirectUris` стає `http://localhost:3300/oauth/oidc/callback`, `webOrigins` стає `http://localhost:3300`, а атрибут `post.logout.redirect.uris` стає `http://localhost:3300/`. Той самий порт замініть у `tests/keycloak_flow.py` (`REDIRECT_URI`) і `tests/test_keycloak_config.py`. У `tests/test_keycloak_integration.py` відхилені адреси повернення використовують порт 3300, а випадок `other-port` стає `http://localhost:3000/oauth/oidc/callback`.

Keycloak імпортує realm лише в порожній том, тож для зміни realm потрібен новий. Це також створить нові паролі демо-користувачів і новий секрет клієнта в `deploy/keycloak/.env`:

```text
make keycloak-reset
make keycloak-up
```

Перевірка зсередини мережі Keycloak:

```text
docker run --rm --network knowledge-service-keycloak_default curlimages/curl:8.11.1 -s \
  http://keycloak:8080/realms/knowledge-service/.well-known/openid-configuration \
  | python3 -c "import json,sys; d=json.load(sys.stdin); print(d['issuer']); print(d['token_endpoint'])"
```

Очікувано:

```text
http://localhost:8180/realms/knowledge-service
http://keycloak:8080/realms/knowledge-service/protocol/openid-connect/token
```

Також запустіть `uv run pytest -m integration tests/test_keycloak_integration.py -q`: він і далі має проходити, бо видавець не змінився.

## Крок 5 — Демокорпус і скрипт наповнення

**Крок із програмуванням.**

**Простими словами:** Новому середовищу потрібно щось, з чого відповідати. Цей крок додає два короткі документи, публічний і лише для engineering, та скрипт, що завантажує їх у базу й робить ембединги (блок 8). Запускати його двічі безпечно.

| Файл | Що містить |
|---|---|
| `deploy/open-webui/demo-corpus/public/vpn-access (all staff).md` | Публічний; у назві є дужки, що перевіряє показ M09-T07 в Open WebUI |
| `deploy/open-webui/demo-corpus/engineering/release-freeze.md` | Доступний лише `/engineering` |
| `deploy/open-webui/principal-directory.json` | Зіставляє групу Source `engineering` з `/engineering` у Keycloak під локальним видавцем |
| `scripts/seed_demo_corpus.py` | Один раз реєструє обидві Sources, синхронізує їх, один раз створює простір ембедингів і робить ембединги для всього, що ще не має вектора |

Скрипт вирішує щодо простору ембедингів раніше, ніж будь-що записує. Він відмовляється працювати з базою, де поточна модель ембедингів інша, і з базою, де простір цієї моделі є, але не поточний. В обох випадках пошук ніколи не прочитав би нові вектори. Якщо робоча копія переїхала, повторний запуск оновлює шлях до теки кожної Source. Якщо два запуски стартують одночасно, один може зупинитися з «another run is synchronizing ...; run this again» замість трасування стеку. Він повертає звіт, по рядку на теку й на Document, і тести його порівнюють.

Створіть `deploy/open-webui/demo-corpus/public/vpn-access (all staff).md`:

```markdown
# VPN access (all staff)

Every employee connects to the office network through the company VPN.
Install the VPN client from the self-service portal, then sign in with
your work account.

The VPN disconnects after 12 hours. Reconnect to keep working; your
files are not affected.

If the client shows error 4031, your device certificate has expired.
Open the self-service portal and choose "Renew device certificate".
```

Створіть `deploy/open-webui/demo-corpus/engineering/release-freeze.md`:

```markdown
# Release freeze

The weekly release freeze starts every Thursday at 16:00 Kyiv time and
ends on Monday at 10:00. During the freeze only fixes for incidents of
severity 1 or 2 may be deployed.

To deploy during the freeze, the on-call engineer opens a change request
in the `#release-freeze` channel and names the incident ID.
```

Створіть `deploy/open-webui/principal-directory.json`:

```json
{
  "issuer": "http://localhost:8180/realms/knowledge-service",
  "users": {},
  "groups": {"engineering": "/engineering"}
}
```

Створіть `scripts/seed_demo_corpus.py`:

```python
"""Load the Open WebUI demo corpus into a local database and embed it.

    make demo-db

Two local Sources come from `deploy/open-webui/demo-corpus/`: `public/`,
readable by everyone, and `engineering/`, readable by the `/engineering`
group of the local Keycloak. Every available Document is then embedded
with the OpenAI model the service searches with, so a Question finds it.

It reads `KNOWLEDGE_SERVICE_DATABASE_URL` and
`KNOWLEDGE_SERVICE_MODEL_API_KEY`, and can run again: the Sources and the
Embedding Space are created once, unchanged Documents are skipped, and
only Chunks without a vector are sent to the model.
"""

import asyncio
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import sqlalchemy as sa
from openai import AsyncOpenAI
from sqlalchemy.dialects.postgresql import insert

from knowledge_service.database import DatabaseRuntime, create_database_runtime
from knowledge_service.embeddings.openai_adapter import (
    OpenAIEmbeddingModel,
    OpenAIEmbeddingSettings,
)
from knowledge_service.embeddings.port import EmbeddingModel
from knowledge_service.embeddings.publication import (
    EmbeddingPublicationStatus,
    publish_document_embeddings,
)
from knowledge_service.identifiers import EmbeddingSpaceId, SourceId
from knowledge_service.ingestion.directory_source import DirectorySource
from knowledge_service.ingestion.sources import (
    SourceAccess,
    SynchronizationSuperseded,
)
from knowledge_service.ingestion.synchronization import synchronize_source
from knowledge_service.persistence.documents import load_available_documents
from knowledge_service.persistence.embeddings import (
    insert_embedding_space,
    load_current_embedding_space_id,
    load_embedding_space_id,
)
from knowledge_service.persistence.schema import embedding_spaces, sources
from knowledge_service.settings import Settings
from knowledge_service.worker.handlers import load_principal_directory

DEMO = Path(__file__).resolve().parents[1] / "deploy/open-webui"
# Fixed IDs, so a second run finds the Sources the first one made.
FOLDERS = {
    "public": (
        SourceId(UUID("6d0a6f1e-8b1c-4c55-9d1a-0b5e3c7a1001")),
        SourceAccess(public=True),
    ),
    "engineering": (
        SourceId(UUID("6d0a6f1e-8b1c-4c55-9d1a-0b5e3c7a1002")),
        SourceAccess(public=False, principals=("group:engineering",)),
    ),
}
EMBEDDING_CONCURRENCY = 2
EMBEDDING_TIMEOUT_SECONDS = 60.0


class SeedRefused(Exception):
    """The database cannot hold the demo corpus as it is."""


async def seed(
    runtime: DatabaseRuntime, model: EmbeddingModel, demo: Path = DEMO
) -> list[str]:
    """Register, synchronize, and embed the demo corpus; one line per step."""
    now = datetime.now(UTC)
    report: list[str] = []
    async with runtime.transaction() as connection:
        # One writer at a time decides whether a current space exists.
        await connection.execute(
            sa.text("LOCK TABLE embedding_spaces IN SHARE ROW EXCLUSIVE MODE")
        )
        # Decided before any write: the search reads only the current space,
        # so vectors of any other space would never be found.
        current = await load_current_embedding_space_id(connection, model.identity)
        if current is None:
            if await connection.scalar(
                sa.select(sa.exists().where(embedding_spaces.c.is_current))
            ):
                raise SeedRefused("another embedding model is current")
            if await load_embedding_space_id(connection, model.identity) is not None:
                raise SeedRefused("this model's embedding space is not current")
            await insert_embedding_space(
                connection,
                space_id=EmbeddingSpaceId(uuid4()),
                identity=model.identity,
                is_current=True,
                created_at=now,
            )
        for folder, (source_id, _) in FOLDERS.items():
            await connection.execute(
                insert(sources)
                .values(
                    source_id=source_id.value,
                    kind="local_directory",
                    location=str(demo / "demo-corpus" / folder),
                    display_name=f"Demo corpus: {folder}",
                    enabled=True,
                    created_at=now,
                    updated_at=now,
                )
                # The checkout may have moved since the first run.
                .on_conflict_do_update(
                    index_elements=["source_id"],
                    set_={"location": str(demo / "demo-corpus" / folder)},
                )
            )
    directory = load_principal_directory(demo / "principal-directory.json")
    for folder, (source_id, access) in FOLDERS.items():
        try:
            summary = await synchronize_source(
                runtime,
                DirectorySource(demo / "demo-corpus" / folder, access=access),
                source_id=source_id,
                observed_at=now,
                principal_directory=directory,
            )
        except SynchronizationSuperseded:
            raise SeedRefused(
                f"another run is synchronizing {folder}/; run this again"
            ) from None
        if summary.quarantined or summary.unresolved:
            raise SeedRefused(f"{folder}/ could not be ingested completely")
        changes = sorted(f"{n} {change}" for change, n in summary.changes.items())
        report.append(f"{folder}: {', '.join(changes)}")
    async with runtime.transaction() as connection:
        documents = [
            document
            for source_id, _ in FOLDERS.values()
            for document in await load_available_documents(
                connection, source_id=source_id
            )
        ]
    for document in documents:
        publication = await publish_document_embeddings(
            runtime,
            model,
            document_id=document.document_id,
            concurrency=EMBEDDING_CONCURRENCY,
            request_id=uuid4(),
            timeout_seconds=EMBEDDING_TIMEOUT_SECONDS,
            now=datetime.now(UTC),
        )
        if publication.status not in (
            EmbeddingPublicationStatus.PUBLISHED,
            EmbeddingPublicationStatus.UNCHANGED,
        ):
            raise SeedRefused(f"{document.provenance.external_id} was not embedded")
        report.append(f"{document.provenance.external_id}: {publication.status}")
    return report


async def main() -> int:
    settings = Settings()
    if settings.model_api_key is None:
        sys.stderr.write("KNOWLEDGE_SERVICE_MODEL_API_KEY is required\n")
        return 1
    runtime = create_database_runtime(settings)
    try:
        async with AsyncOpenAI(
            api_key=settings.model_api_key.get_secret_value()
        ) as client:
            model = OpenAIEmbeddingModel(client, OpenAIEmbeddingSettings())
            report = await seed(runtime, model)
    except SeedRefused as refused:
        sys.stderr.write(f"demo corpus not loaded: {refused}\n")
        return 1
    finally:
        await runtime.dispose()
    sys.stdout.write("".join(f"{line}\n" for line in report))
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
```

Перевірка: `uv run ruff check scripts/seed_demo_corpus.py` проходить. Насправді ви запустите його на кроці 10.

## Крок 6 — Секрет Open WebUI і файл Compose

**Крок із програмуванням.**

**Простими словами:** Цей крок описує контейнер Open WebUI: який саме образ запускати, який порт показати на вашому Mac, як входять користувачі, куди йдуть чати й що вимкнути. Маленький скрипт один раз створює єдиний потрібний йому секрет.

Скрипт секрету повторює `scripts/keycloak_env.py`. Він записує `WEBUI_SECRET_KEY` у `deploy/open-webui/.env`, який ігнорує Git і може читати лише ви. Наявний файл він зберігає, бо новий ключ розлогінив би всіх і зробив би збережені токени Keycloak нечитабельними. Файл із порожнім секретом він відкидає, бо Compose теж його відкине й пошле вас назад сюди. Збережений файл знову стає доступним лише власнику. Будь-що інше на цьому місці, наприклад зламане посилання, отримує зрозуміле повідомлення замість трасування стеку.

Створіть `scripts/open_webui_env.py`:

```python
"""Create the local Open WebUI's secret once, in a file Git ignores.

`make open-webui-up` runs this before starting Open WebUI. It writes
`deploy/open-webui/.env` with a random `WEBUI_SECRET_KEY`, readable by the
owner only, and prints the file's name but never the value. The key signs
Open WebUI's sessions and encrypts the Keycloak tokens it stores, so an
existing file is kept: a new key would sign everyone out and make the
stored tokens unreadable. `make open-webui-reset` starts over.
"""

import os
import secrets
import sys
from pathlib import Path

DEFAULT_PATH = Path(__file__).resolve().parents[1] / "deploy/open-webui/.env"
NAME = "WEBUI_SECRET_KEY"


def main(argv: list[str]) -> int:
    path = Path(argv[1]) if len(argv) > 1 else DEFAULT_PATH
    if path.exists():
        lines = path.read_text(encoding="utf-8").splitlines()
        values = [
            line.split("=", 1)[1] for line in lines if line.startswith(f"{NAME}=")
        ]
        if not values or not values[0].strip():
            sys.stderr.write(
                f"{path.name} lacks {NAME}; run `make open-webui-reset` to start over\n"
            )
            return 1
        # A copy or an editor may have left it readable by others.
        path.chmod(0o600)
        sys.stdout.write(f"kept the existing {path.name}\n")
        return 0
    try:
        # O_EXCL: never replace or follow a file that is already there,
        # such as one another run created meanwhile, or a broken symlink.
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        sys.stderr.write(f"{path.name} is in the way; remove it, then run this again\n")
        return 1
    with os.fdopen(descriptor, "w", encoding="utf-8") as file:
        file.write("# Local Open WebUI secret; generated, never commit.\n")
        file.write(f"{NAME}={secrets.token_urlsafe(32)}\n")
    sys.stdout.write(f"created {path.name} with 1 secret\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
```

Файл Compose, налаштування за налаштуванням:

| Група | Налаштування | Чому |
|---|---|---|
| Образ | `v0.13.5@sha256:e0dc5a8b...` | Ті самі байти на кожній машині |
| Адреса | `WEBUI_URL`, `CORS_ALLOW_ORIGIN`, порт `127.0.0.1:3300` | Єдина адреса повернення realm; доступно лише з цього Mac |
| Файл головніший | `ENABLE_PERSISTENT_CONFIG: "false"` | Інакше налаштування, збережені в екранах адміна, після перезапуску переважили б цей файл |
| Вхід | `ENABLE_OAUTH_SIGNUP`, значення `OAUTH_*` і `OPENID_*`; форма входу, вхід за паролем і реєстрація вимкнені | Keycloak — єдиний шлях усередину; PKCE S256, як вимагає realm |
| Підключення | Ollama вимкнено; одна базова адреса; порожній ключ; `system_oauth` | Блок 2 |
| Фонові виклики | шість `ENABLE_*_GENERATION: "false"`; вебпошук вимкнено | Блок 6 |
| Приватні чати | доступ адміна до чатів, експорт адміном, поширення й community sharing вимкнені | Блок 7 |
| Завантаження | `OFFLINE_MODE: "true"` | Інакше Open WebUI завантажує модель ембедингів для власного пошуку документів, який ми не використовуємо |
| Мережі | `default` + зовнішня `knowledge-service-keycloak_default`; `host.docker.internal:host-gateway` | Блок 3 |
| Здоров'я | `curl -fsS http://127.0.0.1:8080/health` | `docker compose up --wait` повертається, лише коли все готове |

Створіть `deploy/open-webui/compose.yaml`:

```yaml
# Local, non-production Open WebUI for the knowledge service (M09-T08).
#
# Start it with `make open-webui-up` after `make keycloak-up` and the API
# (`make api`). Open WebUI is only a client: users sign in through
# Keycloak, and every chat goes to the API's OpenAI-compatible adapter
# with that user's own access token. Nothing here holds a credential:
# the client secret comes from deploy/keycloak/.env and the session key
# from deploy/open-webui/.env, both generated and ignored by Git.
name: knowledge-service-open-webui

services:
  open-webui:
    # Open WebUI v0.13.5, pinned by digest so every machine runs the same image.
    image: ghcr.io/open-webui/open-webui:v0.13.5@sha256:e0dc5a8bf5c71cadf339d1e7b9408b357da75fb2854f82cad57a1609fadf2a22
    environment:
      # The address browsers use; OAuth redirects are built from it.
      WEBUI_URL: http://localhost:3300
      # Signs Open WebUI's sessions and encrypts the Keycloak tokens it keeps.
      WEBUI_SECRET_KEY: ${WEBUI_SECRET_KEY:?run make open-webui-up}
      # Only pages from this address may call Open WebUI from a browser.
      CORS_ALLOW_ORIGIN: http://localhost:3300
      # No downloads at start: Open WebUI's own document search and its
      # embedding model stay unused, because the API is the knowledge base.
      OFFLINE_MODE: "true"
      # This file is the configuration: values saved in the admin screens
      # never override it after a restart.
      ENABLE_PERSISTENT_CONFIG: "false"

      # Sign-in through Keycloak only: no local passwords, no sign-up form.
      ENABLE_LOGIN_FORM: "false"
      ENABLE_PASSWORD_AUTH: "false"
      ENABLE_SIGNUP: "false"
      ENABLE_OAUTH_SIGNUP: "true"
      # Every Keycloak user may chat; the API decides what they may read.
      DEFAULT_USER_ROLE: user
      OAUTH_PROVIDER_NAME: Keycloak
      OAUTH_CLIENT_ID: open-webui
      OAUTH_CLIENT_SECRET: ${KS_OPEN_WEBUI_CLIENT_SECRET:?run make keycloak-up}
      # Read over Keycloak's network; the document sends browsers to
      # localhost:8180 and Open WebUI's own calls to keycloak:8080.
      OPENID_PROVIDER_URL: http://keycloak:8080/realms/knowledge-service/.well-known/openid-configuration
      OPENID_REDIRECT_URI: http://localhost:3300/oauth/oidc/callback
      OAUTH_SCOPES: openid email profile
      OAUTH_CODE_CHALLENGE_METHOD: S256

      # One connection: the API's OpenAI-compatible adapter on the host.
      ENABLE_OLLAMA_API: "false"
      ENABLE_OPENAI_API: "true"
      OPENAI_API_BASE_URLS: http://host.docker.internal:8000/openai/v1
      OPENAI_API_KEYS: ""
      # system_oauth: send the signed-in user's Keycloak access token as
      # the bearer token, refreshed by Open WebUI before it expires.
      OPENAI_API_CONFIGS: '{"0": {"enable": true, "auth_type": "system_oauth"}}'

      # No background calls to the model: each would be a paid Question
      # the user never asked, and the adapter refuses their parameters.
      ENABLE_TITLE_GENERATION: "false"
      ENABLE_TAGS_GENERATION: "false"
      ENABLE_FOLLOW_UP_GENERATION: "false"
      ENABLE_AUTOCOMPLETE_GENERATION: "false"
      ENABLE_SEARCH_QUERY_GENERATION: "false"
      ENABLE_RETRIEVAL_QUERY_GENERATION: "false"
      ENABLE_WEB_SEARCH: "false"

      # Chats hold Answers, and an Answer holds Document text. Nobody else
      # may read a user's chats: not Open WebUI's admin, whose own grants
      # may not allow that text, and not through a share or an export.
      ENABLE_ADMIN_CHAT_ACCESS: "false"
      ENABLE_ADMIN_EXPORT: "false"
      USER_PERMISSIONS_CHAT_SHARE: "false"
      USER_PERMISSIONS_CHAT_EXPORT: "false"
      ENABLE_COMMUNITY_SHARING: "false"
    ports:
      - "127.0.0.1:3300:8080"
    extra_hosts:
      # The API runs on the host, not in Compose.
      - "host.docker.internal:host-gateway"
    networks:
      - default
      - keycloak
    healthcheck:
      test: ["CMD", "curl", "-fsS", "http://127.0.0.1:8080/health"]
      interval: 5s
      timeout: 5s
      retries: 60
    volumes:
      # Users, chats, and Open WebUI's own settings.
      - open-webui-data:/app/backend/data

networks:
  keycloak:
    # Made by `make keycloak-up`; Keycloak answers there as `keycloak`.
    name: knowledge-service-keycloak_default
    external: true

volumes:
  open-webui-data:
```

Перевірка: `uv run python scripts/open_webui_env.py /tmp/owui-test.env` друкує `created owui-test.env with 1 secret`; повторний запуск друкує `kept the existing owui-test.env`. Потім видаліть цей тестовий файл.

## Крок 7 — Цілі Makefile

**Крок із програмуванням.**

**Простими словами:** П'ять команд правильно запускають і зупиняють частини: створити демобазу й наповнити її, запустити API, а також запустити, зупинити чи прибрати Open WebUI.

| Ціль | Що робить |
|---|---|
| `demo-db` | Створює `knowledge_service_demo`, якщо її немає, мігрує її, запускає скрипт наповнення |
| `api` | Запускає `create_service` через uvicorn на `127.0.0.1:8000` з демобазою й локальним видавцем |
| `open-webui-up` | Один раз створює секрет, потім `docker compose up -d --wait` з обома файлами `.env` |
| `open-webui-down` | Зупиняє його, зберігаючи користувачів і чати |
| `open-webui-reset` | Прибирає контейнер, його том і секрет |

Демобаза ніколи не є тестовою базою: ту спорожнюють інтеграційні тести. `DEMO_URL` — шматок shell, з якого починаються обидва рецепти. Він будує адресу так само, як `make test-integration`, а потім замінює назву бази. Якщо контейнера немає, він зупиняє рецепт замість передати далі порожню адресу. Пароль читається під час запуску й ніде не зберігається. `DEMO_DATABASE_URL` може її замінити; експортований `KNOWLEDGE_SERVICE_DATABASE_URL` — ні, тож shell, налаштований для тестів, ніколи не спрямує демо на тестову базу. `api` запускає uvicorn прямо з `.venv`, як `worker`, щоб Ctrl+C зупиняв його акуратно, і без журналу доступу: телеметрія приховала б кожен рядок доступу до порожнього `[redacted]`.

У рядку `.PHONY`, після `worker-relay`, додайте `demo-db api open-webui-up open-webui-down open-webui-reset`. Потім додайте цей блок над «Combined checks and git hooks» (рядки рецептів починаються з табуляції):

```make
# ---------------------------------------------------------------------------
# Local product: the API, its demo corpus, and Open WebUI (M09-T08)
# ---------------------------------------------------------------------------

# The API and the demo corpus use their own database in the local container,
# never the test database, which the integration tests empty. The URL is the
# test URL with the database name swapped, built at run time so the password
# stays out of files, and the recipe stops when it cannot be built.
# DEMO_DATABASE_URL replaces it; an exported KNOWLEDGE_SERVICE_DATABASE_URL
# does not, so a shell set up for other work never points the demo elsewhere.
DEMO_DB ?= knowledge_service_demo
LOCAL_ISSUER ?= http://localhost:8180/realms/knowledge-service
DEMO_URL = url="$${DEMO_DATABASE_URL:-}"; \
	if [ -z "$$url" ]; then \
		url="$$(uv run python scripts/test_database_url.py $(TEST_DB_CONTAINER))" || exit 1; \
		url="$${url%/*}/$(DEMO_DB)"; \
	fi
OPEN_WEBUI_COMPOSE = docker compose -f deploy/open-webui/compose.yaml --env-file deploy/keycloak/.env --env-file deploy/open-webui/.env
OPEN_WEBUI_PROJECT = knowledge-service-open-webui

demo-db: ## Create and migrate the demo database, then load and embed the demo corpus
	@if [ -z "$$DEMO_DATABASE_URL" ]; then \
		docker exec $(TEST_DB_CONTAINER) sh -c 'psql -U "$$POSTGRES_USER" -d postgres -Atc "SELECT datname FROM pg_database" | grep -qx $(DEMO_DB) || createdb -U "$$POSTGRES_USER" $(DEMO_DB)' || exit 1; \
	fi
	@$(DEMO_URL); \
	KNOWLEDGE_SERVICE_DATABASE_URL="$$url" uv run alembic upgrade head && \
	KNOWLEDGE_SERVICE_DATABASE_URL="$$url" uv run python scripts/seed_demo_corpus.py

# From .venv directly, like the worker, so Ctrl+C stops uvicorn gracefully.
# No access log: telemetry would redact each line to nothing (M07-T12).
api: ## Serve the API on 127.0.0.1:8000 against the demo database
	@uv sync --locked --quiet
	@$(DEMO_URL); \
	KNOWLEDGE_SERVICE_DATABASE_URL="$$url" \
	KNOWLEDGE_SERVICE_OIDC_ISSUER="$${KNOWLEDGE_SERVICE_OIDC_ISSUER:-$(LOCAL_ISSUER)}" \
		.venv/bin/uvicorn --factory knowledge_service.service:create_service \
		--host 127.0.0.1 --port 8000 --no-access-log

open-webui-up: ## Start the local Open WebUI on http://localhost:3300 (needs keycloak-up)
	uv run python scripts/open_webui_env.py
	$(OPEN_WEBUI_COMPOSE) up -d --wait

open-webui-down: ## Stop the local Open WebUI and keep its users and chats
	docker compose -p $(OPEN_WEBUI_PROJECT) down

# By project name, so it works even when .env is missing.
open-webui-reset: ## Remove the local Open WebUI, its volume, and its secret
	docker compose -p $(OPEN_WEBUI_PROJECT) down -v
	rm -f deploy/open-webui/.env
```

Перевірка: `make -n api` друкує команду uvicorn з `--no-access-log`, а `make -n demo-db` друкує перевірку `createdb`. Жодна з них нічого не запускає.

## Крок 8 — Тести конфігурації Open WebUI

**Крок із програмуванням.**

**Простими словами:** Ці тести читають як текст файл Compose, realm і файл Compose для Keycloak і падають, коли ті перестають узгоджуватися. Приклади: порт, що більше не збігається з адресою повернення, спільний ключ замість токена користувача, знову ввімкнений фоновий виклик, увімкнений доступ адміна до чатів або секрет, записаний у файл. Два тести перелічують *усе*, що може містити сервіс, тож нове налаштування чи ключ падає, доки хтось його не перегляне й не додасть до списку.

| Група | Тести |
|---|---|
| Образ і мережа | закріплений версією й дайджестом; рівно один порт, на `127.0.0.1` і порту realm; лише перелічені ключі сервісу (без `network_mode`, без `env_file`); мережа Keycloak за її назвою в Compose; налаштування зворотного каналу |
| Вхід | клієнт realm з S256; без локального входу; секрети лише як `${NAME:?...}`; файл переважає збережені налаштування |
| Підключення | одна базова адреса, що закінчується на `COMPATIBLE_PREFIX`; `system_oauth`; рівно перелічені налаштування; кожна фонова задача вимкнена; ніхто інший не читає чати користувача; офлайн; без вебпошуку |
| Демокорпус | каталог принципалів називає локального видавця й лише групи realm |
| Скрипт секрету | випадковий, лише для власника, ніколи не друкується; зберігається; файл без нього чи з порожнім відкидається; збережений файл стає лише для власника; зламане посилання відкидається зрозуміло |

Створіть `tests/test_open_webui_config.py`:

```python
"""The local Open WebUI: pinned, signed in through Keycloak, a client only.

These tests read the files as text, like the Keycloak configuration tests,
so a value that drifts from the realm or the API fails here before anyone
starts a container.
"""

import json
import re
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from knowledge_service.app import COMPATIBLE_PREFIX

ROOT = Path(__file__).resolve().parents[1]
OPEN_WEBUI = ROOT / "deploy/open-webui"
KEYCLOAK = ROOT / "deploy/keycloak"
SCRIPT = ROOT / "scripts/open_webui_env.py"
SETTING = re.compile(r"^      ([A-Z0-9_]+): (.+)$", re.MULTILINE)
REQUIRED = re.compile(r"^\$\{([A-Z0-9_]+):\?[^}]+\}$")
# Every background call Open WebUI can make to a model on its own.
TASKS = (
    "ENABLE_TITLE_GENERATION",
    "ENABLE_TAGS_GENERATION",
    "ENABLE_FOLLOW_UP_GENERATION",
    "ENABLE_AUTOCOMPLETE_GENERATION",
    "ENABLE_SEARCH_QUERY_GENERATION",
    "ENABLE_RETRIEVAL_QUERY_GENERATION",
)

PRIVATE_CHATS = (
    "ENABLE_ADMIN_CHAT_ACCESS",
    "ENABLE_ADMIN_EXPORT",
    "USER_PERMISSIONS_CHAT_SHARE",
    "USER_PERMISSIONS_CHAT_EXPORT",
    "ENABLE_COMMUNITY_SHARING",
)
EXPECTED_SETTINGS = {
    "WEBUI_URL",
    "WEBUI_SECRET_KEY",
    "CORS_ALLOW_ORIGIN",
    "OFFLINE_MODE",
    "ENABLE_PERSISTENT_CONFIG",
    "ENABLE_LOGIN_FORM",
    "ENABLE_PASSWORD_AUTH",
    "ENABLE_SIGNUP",
    "ENABLE_OAUTH_SIGNUP",
    "DEFAULT_USER_ROLE",
    "OAUTH_PROVIDER_NAME",
    "OAUTH_CLIENT_ID",
    "OAUTH_CLIENT_SECRET",
    "OPENID_PROVIDER_URL",
    "OPENID_REDIRECT_URI",
    "OAUTH_SCOPES",
    "OAUTH_CODE_CHALLENGE_METHOD",
    "ENABLE_OLLAMA_API",
    "ENABLE_OPENAI_API",
    "OPENAI_API_BASE_URLS",
    "OPENAI_API_KEYS",
    "OPENAI_API_CONFIGS",
    *TASKS,
    "ENABLE_WEB_SEARCH",
    *PRIVATE_CHATS,
}


def compose() -> str:
    return (OPEN_WEBUI / "compose.yaml").read_text()


def service_block() -> list[str]:
    """The lines of the `open-webui` service, up to the next top-level key."""
    lines = compose().split("services:\n", 1)[1].splitlines()
    end = next(i for i, line in enumerate(lines) if re.match(r"^\S", line))
    return lines[:end]


def block(key: str) -> list[str]:
    """The lines under one key of the service, such as `ports`."""
    lines = service_block()
    start = lines.index(f"    {key}:") + 1
    end = next(
        (
            i
            for i, line in enumerate(lines[start:], start)
            if re.match(r"^ {0,4}\S", line)
        ),
        len(lines),
    )
    return [
        line
        for line in lines[start:end]
        if line.strip() and not line.strip().startswith("#")
    ]


def environment() -> dict[str, str]:
    """The service's environment, quotes around a value removed."""
    found = {name: value.strip() for name, value in SETTING.findall(compose())}
    return {
        name: value[1:-1] if value[:1] in "'\"" and value[-1:] == value[:1] else value
        for name, value in found.items()
    }


def realm() -> dict[str, Any]:
    return json.loads((KEYCLOAK / "knowledge-service-realm.json").read_text())


def realm_client() -> dict[str, Any]:
    (found,) = [c for c in realm()["clients"] if c["clientId"] == "open-webui"]
    return found


def keycloak_issuer() -> str:
    hostname = re.search(r"KC_HOSTNAME: (\S+)", (KEYCLOAK / "compose.yaml").read_text())
    assert hostname is not None
    return f"{hostname[1]}/realms/{realm()['realm']}"


# --- The image and the network --------------------------------------------------------


def test_the_image_is_pinned_by_version_and_digest() -> None:
    pinned = r"ghcr\.io/open-webui/open-webui:v\d+\.\d+\.\d+@sha256:[0-9a-f]{64}"
    assert re.search(rf"^    image: {pinned}$", compose(), re.MULTILINE)


def test_it_listens_on_this_machine_only_at_the_realms_address() -> None:
    (origin,) = realm_client()["webOrigins"]
    (redirect,) = realm_client()["redirectUris"]
    port = origin.rsplit(":", 1)[1]

    # The whole list: an extra `- 3002:8080` would listen on every address.
    assert block("ports") == [f'      - "127.0.0.1:{port}:8080"']
    assert environment()["WEBUI_URL"] == origin
    assert environment()["CORS_ALLOW_ORIGIN"] == origin
    assert environment()["OPENID_REDIRECT_URI"] == redirect


def test_the_service_sets_only_these_keys() -> None:
    # No `network_mode: host`, `env_file`, extra volumes, or anything else
    # these tests do not read.
    keys = [m[1] for line in service_block() if (m := re.match(r"^    (\w+):", line))]

    assert keys == [
        "image",
        "environment",
        "ports",
        "extra_hosts",
        "networks",
        "healthcheck",
        "volumes",
    ]


def test_it_joins_keycloaks_network_by_its_compose_name() -> None:
    project = re.search(r"^name: (\S+)$", (KEYCLOAK / "compose.yaml").read_text(), re.M)
    assert project is not None

    assert f"name: {project[1]}_default\n    external: true" in compose()
    assert environment()["OPENID_PROVIDER_URL"] == (
        f"http://keycloak:8080/realms/{realm()['realm']}"
        "/.well-known/openid-configuration"
    )


def test_keycloak_answers_server_calls_on_the_address_they_used() -> None:
    # Without it the token endpoint would be localhost:8180, which inside
    # Open WebUI's container is Open WebUI itself.
    assert (
        'KC_HOSTNAME_BACKCHANNEL_DYNAMIC: "true"'
        in (KEYCLOAK / "compose.yaml").read_text()
    )


# --- Sign-in --------------------------------------------------------------------------


def test_users_sign_in_only_through_the_realms_client_with_pkce() -> None:
    env = environment()

    assert env["OAUTH_CLIENT_ID"] == realm_client()["clientId"]
    assert realm_client()["attributes"]["pkce.code.challenge.method"] == "S256"
    assert env["OAUTH_CODE_CHALLENGE_METHOD"] == "S256"
    assert env["ENABLE_OAUTH_SIGNUP"] == "true"
    for local_login in ("ENABLE_LOGIN_FORM", "ENABLE_PASSWORD_AUTH", "ENABLE_SIGNUP"):
        assert env[local_login] == "false", local_login


def test_every_secret_comes_from_a_generated_file() -> None:
    env = environment()

    assert REQUIRED.match(env["OAUTH_CLIENT_SECRET"])[1] == (  # type: ignore[index]
        "KS_OPEN_WEBUI_CLIENT_SECRET"
    )
    assert REQUIRED.match(env["WEBUI_SECRET_KEY"])[1] == "WEBUI_SECRET_KEY"  # type: ignore[index]
    # An OpenAI key would be sent instead of the user's token.
    assert env["OPENAI_API_KEYS"] == ""


def test_the_configuration_in_this_file_wins_over_saved_settings() -> None:
    assert environment()["ENABLE_PERSISTENT_CONFIG"] == "false"


# --- The one connection ---------------------------------------------------------------


def test_the_only_model_connection_is_the_compatible_adapter() -> None:
    env = environment()

    assert env["ENABLE_OLLAMA_API"] == "false"
    assert env["OPENAI_API_BASE_URLS"] == (
        f"http://host.docker.internal:8000{COMPATIBLE_PREFIX}"
    )
    assert ";" not in env["OPENAI_API_BASE_URLS"]


def test_each_chat_carries_the_signed_in_users_own_token() -> None:
    configs = json.loads(environment()["OPENAI_API_CONFIGS"])

    assert configs == {"0": {"enable": True, "auth_type": "system_oauth"}}


def test_the_environment_holds_only_these_settings() -> None:
    # Any other setting, such as OLLAMA_BASE_URL, TASK_MODEL_EXTERNAL, or
    # ENABLE_CODE_INTERPRETER, fails here until it is reviewed and listed.
    assert set(environment()) == EXPECTED_SETTINGS


@pytest.mark.parametrize("setting", PRIVATE_CHATS)
def test_nobody_else_reads_a_users_chats(setting: str) -> None:
    # An Answer holds Document text: an admin or a shared link would show it
    # to someone whose grants were never checked.
    assert environment()[setting] == "false"


@pytest.mark.parametrize("task", TASKS)
def test_open_webui_never_asks_the_model_on_its_own(task: str) -> None:
    assert environment()[task] == "false"


def test_open_webui_downloads_nothing_and_searches_no_web() -> None:
    assert environment()["OFFLINE_MODE"] == "true"
    assert environment()["ENABLE_WEB_SEARCH"] == "false"


# --- The demo corpus ------------------------------------------------------------------


def test_demo_groups_are_the_realms_groups_under_its_issuer() -> None:
    directory = json.loads((OPEN_WEBUI / "principal-directory.json").read_text())
    groups = {f"/{group['name']}" for group in realm()["groups"]}

    assert directory["issuer"] == keycloak_issuer()
    assert set(directory["groups"].values()) <= groups
    assert directory["users"] == {}


# --- The generated secret -------------------------------------------------------------


def generate(path: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603
        [sys.executable, str(SCRIPT), str(path)],
        capture_output=True,
        text=True,
        check=False,
    )


def test_the_secret_is_random_owner_only_and_never_printed(tmp_path: Path) -> None:
    first, second = tmp_path / "a.env", tmp_path / "b.env"

    created = generate(first)
    generate(second)

    assert created.returncode == 0
    value = first.read_text().split("WEBUI_SECRET_KEY=", 1)[1].strip()
    assert len(value) >= 40
    assert value not in created.stdout + created.stderr
    assert value not in second.read_text()
    assert stat.S_IMODE(first.stat().st_mode) == 0o600


def test_an_existing_secret_is_kept(tmp_path: Path) -> None:
    path = tmp_path / ".env"
    generate(path)
    before = path.read_text()

    kept = generate(path)

    assert kept.returncode == 0
    assert path.read_text() == before


def test_a_file_without_the_secret_is_refused(tmp_path: Path) -> None:
    path = tmp_path / ".env"
    path.write_text("# emptied by hand\n")

    refused = generate(path)

    assert refused.returncode == 1
    assert "open-webui-reset" in refused.stderr


def test_an_empty_secret_is_refused(tmp_path: Path) -> None:
    # Compose would refuse it as missing and send the user back here.
    path = tmp_path / ".env"
    path.write_text("WEBUI_SECRET_KEY=\n")

    assert generate(path).returncode == 1


def test_a_kept_secret_is_made_owner_only(tmp_path: Path) -> None:
    path = tmp_path / ".env"
    generate(path)
    path.chmod(0o644)

    generate(path)

    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_a_broken_link_in_the_way_is_refused_plainly(tmp_path: Path) -> None:
    path = tmp_path / ".env"
    path.symlink_to(tmp_path / "missing")

    refused = generate(path)

    assert refused.returncode == 1
    assert "Traceback" not in refused.stderr
    assert not (tmp_path / "missing").exists()
```

Перевірка: `uv run pytest tests/test_open_webui_config.py -q` дає `30 passed`. У прототипі дев'ять змін, які проскочили повз ранішу версію (зайвий порт, порт у довгому синтаксисі, `network_mode: host`, `env_file`, доступ адміна до чатів увімкнено або прибрано, `OLLAMA_BASE_URL`, `TASK_MODEL_EXTERNAL`, `ENABLE_CODE_INTERPRETER`), кожна валила щонайменше один тест.

## Крок 9 — Інтеграційні тести

**Крок із програмуванням.**

**Простими словами:** Два файли тестів використовують справжню інфраструктуру без браузера й без платних викликів. Перший входить у Keycloak кожним демокористувачем і перевіряє, що справжній сервіс приймає їхній токен і показує модель, а змінений токен відкидає. Другий запускає скрипт наповнення на PostgreSQL з підробленою моделлю ембедингів і перевіряє, кому що можна читати і що другий запуск нічого не надсилає.

| Тест | Що доводить |
|---|---|
| `test_a_demo_users_token_lists_the_knowledge_base[alice/bob/carol]` | Справжні ключі Keycloak перевіряють справжні токени в `create_service` |
| `test_a_changed_token_is_refused` | Токен зі зміненим підписом дає 401 `unauthenticated` |
| `test_the_service_is_ready_with_its_database` | Готовність зі справжньою базою |
| `test_the_corpus_is_loaded_embedded_and_granted_as_configured` | Кожен Chunk має вектор; публічне публічне; release-freeze лише для `/engineering` |
| `test_a_second_run_changes_nothing_and_sends_nothing` | Двічі запускати безпечно; жоден пакет не доходить до моделі |
| `test_a_database_searching_another_model_is_left_alone` | Відмова ще до будь-якого запису |
| `test_a_space_that_is_not_current_is_refused_before_any_write` | Простір цієї моделі є, але не поточний: відмова, жодну Source не записано |
| `test_a_moved_checkout_updates_the_sources_location` | Другий запуск з іншої теки оновлює обидва шляхи |
| `test_two_runs_at_once_end_in_a_loaded_corpus_or_a_clear_refusal` | Два запуски одночасно: щонайбільше одна `SeedRefused`, жодної іншої помилки, і кожен Chunk має вектор |

Тести наповнення завантажують скрипт за його шляхом через `importlib`, бо `scripts/` — не пакет, який імпортують тести.

Створіть `tests/test_service_integration.py`:

```python
"""The running service with the local Keycloak and PostgreSQL.

What Open WebUI does first, without a browser or a paid call: a demo user
logs in through Keycloak, and the service built by `create_service`
verifies that token against Keycloak's real keys and lists the model. The
tests skip themselves without Keycloak or the test database.
"""

import logging
from collections.abc import AsyncIterator, Iterator

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr

from keycloak_flow import ISSUER, SECRETS, local_secrets, log_in
from knowledge_service.compatibility.models import DEFAULT_MODEL_ID
from knowledge_service.service import create_service
from knowledge_service.settings import Settings
from knowledge_service.telemetry import TelemetryHandler, remove_telemetry

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def restore_logging() -> Iterator[None]:
    yield
    for handler in list(logging.getLogger().handlers):
        if isinstance(handler, TelemetryHandler):
            remove_telemetry(handler)


@pytest.fixture
async def keycloak() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(timeout=10) as client:
        try:
            found = await client.get(f"{ISSUER}/.well-known/openid-configuration")
        except httpx.TransportError:
            pytest.skip("no local Keycloak: run `make keycloak-up`")
        if not SECRETS.exists():
            pytest.skip("no local Keycloak secrets: run `make keycloak-up`")
        assert found.status_code == 200, "Keycloak answers, but without the realm"
        yield client


@pytest.fixture
async def service(migrated_database: str) -> AsyncIterator[FastAPI]:
    app = create_service(
        Settings(
            database_url=SecretStr(migrated_database),
            model_api_key=SecretStr("not-a-real-key"),
            oidc_issuer=ISSUER,
        )
    )
    async with app.router.lifespan_context(app):
        yield app


async def token_of(keycloak: httpx.AsyncClient, user: str) -> str:
    secrets = local_secrets()
    tokens = await log_in(
        keycloak,
        user,
        secrets[f"KS_{user.upper()}_PASSWORD"],
        client_secret=secrets["KS_OPEN_WEBUI_CLIENT_SECRET"],
    )
    return tokens.access_token


async def get(app: FastAPI, path: str, **headers: str) -> httpx.Response:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        return await client.get(path, headers=headers)


@pytest.mark.parametrize("user", ["alice", "bob", "carol"])
async def test_a_demo_users_token_lists_the_knowledge_base(
    keycloak: httpx.AsyncClient, service: FastAPI, user: str
) -> None:
    token = await token_of(keycloak, user)

    response = await get(service, "/openai/v1/models", Authorization=f"Bearer {token}")

    assert response.status_code == 200
    assert [model["id"] for model in response.json()["data"]] == [DEFAULT_MODEL_ID]


async def test_a_changed_token_is_refused(
    keycloak: httpx.AsyncClient, service: FastAPI
) -> None:
    token = await token_of(keycloak, "alice")
    header, payload, signature = token.split(".")
    flipped = signature[:-2] + ("AA" if signature[-2:] != "AA" else "BB")

    response = await get(
        service,
        "/openai/v1/models",
        Authorization=f"Bearer {header}.{payload}.{flipped}",
    )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthenticated"


async def test_the_service_is_ready_with_its_database(service: FastAPI) -> None:
    response = await get(service, "/health/ready")

    assert response.json() == {"status": "ready"}
```

Створіть `tests/test_demo_corpus_integration.py`:

```python
"""The Open WebUI demo corpus: loaded once, readable only as configured."""

import asyncio
import importlib.util
import shutil
from collections.abc import AsyncIterator, Coroutine
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType
from typing import Any
from uuid import uuid4

import pytest
import sqlalchemy as sa
from pydantic import SecretStr

from fakes import FakeEmbeddingModel
from knowledge_service.access import Subject
from knowledge_service.database import DatabaseRuntime, create_database_runtime
from knowledge_service.embeddings.port import EmbeddingLimits, EmbeddingModelIdentity
from knowledge_service.identifiers import EmbeddingSpaceId
from knowledge_service.identity.context import group_id_for
from knowledge_service.persistence.access import load_readers
from knowledge_service.persistence.embeddings import insert_embedding_space
from knowledge_service.persistence.schema import chunk_embeddings, chunks, sources
from knowledge_service.settings import Settings

pytestmark = pytest.mark.integration

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/seed_demo_corpus.py"
ISSUER = "http://localhost:8180/realms/knowledge-service"
# Long enough for a whole demo Document in one Chunk.
LIMITS = EmbeddingLimits(max_inputs=16, max_input_tokens=2_000, max_batch_tokens=8_000)


def load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("seed_demo_corpus", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
async def runtime(migrated_database: str) -> AsyncIterator[DatabaseRuntime]:
    runtime = create_database_runtime(
        Settings(database_url=SecretStr(migrated_database))
    )
    try:
        yield runtime
    finally:
        await runtime.dispose()


async def count(runtime: DatabaseRuntime, table: sa.Table) -> int:
    async with runtime.transaction() as connection:
        found = await connection.scalar(sa.select(sa.func.count()).select_from(table))
    return int(found or 0)


async def test_the_corpus_is_loaded_embedded_and_granted_as_configured(
    runtime: DatabaseRuntime,
) -> None:
    script = load_script()

    report = await script.seed(runtime, FakeEmbeddingModel(limits=LIMITS))

    assert report == [
        "public: 1 created",
        "engineering: 1 created",
        "vpn-access (all staff).md: published",
        "release-freeze.md: published",
    ]
    assert await count(runtime, chunk_embeddings) == await count(runtime, chunks)
    async with runtime.transaction() as connection:
        public_id, engineering_id = (
            source_id for source_id, _ in script.FOLDERS.values()
        )
        public = await load_readers(
            connection,
            source_id=public_id,
            external_ids=["vpn-access (all staff).md"],
        )
        engineering = await load_readers(
            connection, source_id=engineering_id, external_ids=["release-freeze.md"]
        )
    assert public == {"vpn-access (all staff).md": frozenset({Subject.public()})}
    assert engineering == {
        "release-freeze.md": frozenset(
            {Subject.group(group_id_for(ISSUER, "/engineering"))}
        )
    }


async def test_a_second_run_changes_nothing_and_sends_nothing(
    runtime: DatabaseRuntime,
) -> None:
    script = load_script()
    model = FakeEmbeddingModel(limits=LIMITS)
    await script.seed(runtime, model)
    sent = len(model.batches)

    report = await script.seed(runtime, model)

    assert report == [
        "public: 1 unchanged",
        "engineering: 1 unchanged",
        "vpn-access (all staff).md: unchanged",
        "release-freeze.md: unchanged",
    ]
    assert len(model.batches) == sent


async def test_a_database_searching_another_model_is_left_alone(
    runtime: DatabaseRuntime,
) -> None:
    script = load_script()
    async with runtime.transaction() as connection:
        await insert_embedding_space(
            connection,
            space_id=EmbeddingSpaceId(uuid4()),
            identity=EmbeddingModelIdentity(
                provider="other", model="other-embedding", dimensions=8
            ),
            is_current=True,
            created_at=datetime.now(UTC),
        )

    with pytest.raises(script.SeedRefused, match="another embedding model"):
        await script.seed(runtime, FakeEmbeddingModel(limits=LIMITS))

    assert await count(runtime, sources) == 0


async def test_a_space_that_is_not_current_is_refused_before_any_write(
    runtime: DatabaseRuntime,
) -> None:
    # This model's own space exists, but the search reads another one.
    script = load_script()
    model = FakeEmbeddingModel(limits=LIMITS)
    async with runtime.transaction() as connection:
        await insert_embedding_space(
            connection,
            space_id=EmbeddingSpaceId(uuid4()),
            identity=model.identity,
            is_current=False,
            created_at=datetime.now(UTC),
        )

    with pytest.raises(script.SeedRefused, match="not current"):
        await script.seed(runtime, model)

    assert await count(runtime, sources) == 0


async def test_a_moved_checkout_updates_the_sources_location(
    runtime: DatabaseRuntime, tmp_path: Path
) -> None:
    script = load_script()
    moved = tmp_path / "open-webui"
    shutil.copytree(script.DEMO, moved)
    await script.seed(runtime, FakeEmbeddingModel(limits=LIMITS))

    await script.seed(runtime, FakeEmbeddingModel(limits=LIMITS), moved)

    async with runtime.transaction() as connection:
        locations = set(await connection.scalars(sa.select(sources.c.location)))
    assert locations == {
        str(moved / "demo-corpus" / "public"),
        str(moved / "demo-corpus" / "engineering"),
    }


async def test_two_runs_at_once_end_in_a_loaded_corpus_or_a_clear_refusal(
    runtime: DatabaseRuntime,
) -> None:
    script = load_script()

    runs: list[Coroutine[Any, Any, list[str]]] = [
        script.seed(runtime, FakeEmbeddingModel(limits=LIMITS)) for _ in range(2)
    ]
    outcomes = await asyncio.gather(*runs, return_exceptions=True)

    failures = [o for o in outcomes if isinstance(o, BaseException)]
    assert all(isinstance(f, script.SeedRefused) for f in failures), failures
    assert len(failures) < 2
    assert await count(runtime, chunk_embeddings) == await count(runtime, chunks)
```

Перевірка: коли Keycloak працює, ці два файли дають `11 passed`. Без Keycloak 5 тестів першого файлу пропускаються. Три останні тести наповнення написано після огляду; кожен падав на ранішій версії скрипту.

### Крок 9, продовження — Список джерел, як його показує Open WebUI

**Крок із програмуванням.** Цю частину знайдено під час кроку 10, пункт 8, тож у першій версії уроку її не було.

**Простими словами:** M09-T07 писав дужки й квадратні дужки назви як символьні посилання HTML, наприклад `&#40;`, бо парсер CommonMark перетворює їх назад на `(`. Open WebUI цього не робить: рядок джерела мав вигляд `vpn-access &#40;all staff&#41;`. Цей крок пише звичайні дужки, але так, що вони й далі не відкривають ні посилання, ні формули.

Що показав Open WebUI v0.13.5, перевірено редагуванням тексту відповіді в чаті:

| Написано | Показано | Чому це важливо |
|---|---|---|
| `&#40;all staff&#41;`, `&lpar;`, навіть `&amp;` | точно як набрано | Жодне символьне посилання не розкодовується |
| `\(b\)` або `\[x\]` | формула | Пара зі зворотною скісною рискою — це математика, її читають раніше за екранування Markdown |
| `\(x)` або `\[x]` (відкривна екранована, закривна гола) | `(x)`, `[x]` | Формулі потрібна закривна `\)` або `\]` |
| `\[x]` одразу перед `(http\:\/\/evil.test)` | звичайний текст | Екранована `[` не відкриває посилання |
| `\\(x\\)`, `\\[x\\]` поза посиланням | `\(x\)`, `\[x\]` | Екранована зворотна скісна риска не починає формулу |
| `[a \\[y\\]](<url>)`, у тексті посилання | `a` і формула | У тексті посилання гола дужка після зворотної скісної риски — це математика |

Звідси правило: екранувати кожен знак пунктуації ASCII зворотною скісною рискою, як і раніше, але `)` і `]` лишати голими. Без `\)` чи `\]` формула не закриється, а коли кожна `[` і `(` екранована, посилання не відкриється. У тексті посилання гола `]` обірвала б його раніше, тому там парні дужки лишаються голими, що CommonMark дозволяє, а непарна, або та, що стоїть одразу після зворотної скісної риски, лишається символьним посиланням. Така назва показує `&#93;` як набрано: некрасиво, але нічого не запускає, і трапляється рідко.

У `src/knowledge_service/compatibility/citations.py` замініть абзац docstring модуля, що починається з `- **Text stays text.**`, щоб він закінчувався так:

```text
  become an automatic link; the reader sees the title exactly. Closing
  parentheses and brackets are the marks left as they are: Open WebUI reads
  `\\(...\\)` and `\\[...\\]` as math before Markdown's escapes, and math needs
  its closing `\\)` or `\\]`. With every opening one escaped, neither closing
  mark can end a link. Inside a link's text, where a bare `]` would end it,
  brackets that pair up stay as they are, and only an unpaired one is
  written as a character reference, such as `&#93;`, which Open WebUI shows
  as typed (M09-T08).
```

Замініть константу `_REFERENCES` і її коментар на:

```python
# Left unescaped: `\\)` or `\\]` would close math in Open WebUI.
_UNESCAPED: Final = frozenset(")]")
# An unpaired bracket inside a link's text: a bare one would end or open a
# link there, and a backslash pair would be math.
_REFERENCES: Final = {"[": "&#91;", "]": "&#93;"}
```

Замініть `_line` на:

```python
def _line(citation: CitationPayload) -> str:
    named = _label(citation.title, citation.heading_path)
    link = web_link(citation.source_link)
    if link is not None:
        text = _plain(named or link, link_text=True)
        # An angle-bracket destination may hold parentheses; `display_url`
        # already refused `<`, `>`, spaces, and line breaks.
        destination = f"(<{link}>)"
        return f"[{text}]{destination}"
    label = _plain(named)
    location = _single_line(citation.source_link or "")
    if not location:
        return label
    code = _code(location)
    return f"{label} ({code})" if label else code
```

А `_plain` — на ці дві функції:

```python
def _plain(value: str, *, link_text: bool = False) -> str:
    """`value` on one line, with every ASCII punctuation mark escaped
    except a closing parenthesis or bracket; in a link's text, brackets
    that pair up are kept and unpaired ones become character references."""
    text = _single_line(value)
    paired = _paired_brackets(text) if link_text else frozenset[int]()
    return "".join(
        character
        if index in paired
        else _REFERENCES[character]
        if link_text and character in _REFERENCES
        else f"\\{character}"
        if character in _PUNCTUATION and character not in _UNESCAPED
        else character
        for index, character in enumerate(text)
    )


def _paired_brackets(text: str) -> frozenset[int]:
    """The positions of square brackets that close what they open.

    A bracket right after a backslash never counts: in a link's text, Open
    WebUI reads `\\[y\\]` as math even when each backslash is escaped.
    """
    opened: list[int] = []
    paired: set[int] = set()
    for index, character in enumerate(text):
        if index and text[index - 1] == "\\":
            continue
        if character == "[":
            opened.append(index)
        elif character == "]" and opened:
            paired.update((opened.pop(), index))
    return frozenset(paired)
```

У `tests/test_compatible_citations.py` додайте `import re` нагорі, а під `MARKDOWN` додайте:

```python
# A closing parenthesis or bracket after an odd number of backslashes:
# Open WebUI would read it as the end of math.
MATH_CLOSER: Final = re.compile(r"(?<!\\)(?:\\\\)*\\[)\]]")
# A bare bracket right after a backslash shown as text.
BACKSLASH_BRACKET: Final = re.compile(r"\\\\[\[\]]")
```

Замініть `test_a_title_is_never_read_as_math` (її параметри лишаються):

```python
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
    # Open WebUI reads `\\(...\\)` and `\\[...\\]` as math, so no closing
    # parenthesis or bracket may follow an escaping backslash. Nor is a
    # character reference written: Open WebUI shows `&#40;` as typed.
    for link in (None, WIKI):
        section = sources_section(
            [cited(title=title, heading_path="Setup (v2)", source_link=link)],
            Language.ENGLISH,
        )

        assert MATH_CLOSER.search(section) is None
        if link is None:
            assert "&#" not in section
        else:
            # In a link's text Open WebUI reads `\\[y\\]` as math even when
            # each backslash is escaped.
            assert BACKSLASH_BRACKET.search(section) is None
        assert items(section) == [f"{title} — Setup (v2)"]
```

І додайте перед тестом закритих огорож:

```python
@pytest.mark.parametrize("title", ["Leave ] policy", "Leave [ policy", "a ] b [ c"])
def test_an_unpaired_bracket_in_a_link_is_a_character_reference(title: str) -> None:
    # A bare one would end or open the link; a backslash pair would be math.
    section = sources_section(
        [cited(title=title, heading_path=None, source_link=WIKI)], Language.ENGLISH
    )

    assert items(section) == [title]
    assert links(section) == [MARKDOWN.normalizeLink(WIKI)]
    assert MATH_CLOSER.search(section) is None
```

Перевірка: `uv run pytest tests/test_compatible_citations.py -q` дає `58 passed`. Якщо прибрати рядок `if index and text[index - 1] == "\\":`, падає рівно випадок `Formula` у `test_a_title_is_never_read_as_math`.

## Крок 10 — Запустити все й поспілкуватися

**У цьому кроці програмування немає.**

Це головна перевірка уроку: нове локальне середовище знаходить модель і завершує стримінгову розмову з цитуваннями. Робіть у такому порядку. Порт 3300 має бути вільним (блок 9).

1. `make keycloak-up` (уже зроблено на кроці 4).
2. `make demo-db`. Очікувані останні рядки:

   ```text
   public: 1 created
   engineering: 1 created
   vpn-access (all staff).md: published
   release-freeze.md: published
   ```

   Запустіть удруге: кожен рядок каже `unchanged`.
3. У другому терміналі `make api`. Потім `curl -s http://127.0.0.1:8000/health/ready` дає `{"status":"ready"}`, а `curl -s http://127.0.0.1:8000/openai/v1/models` дає 401 у форматі OpenAI.
4. `make open-webui-up`. Команда повертається, коли контейнер здоровий, уперше приблизно за 30 секунд.
5. Відкрийте `http://localhost:3300`. Єдина кнопка — «Continue with Keycloak». Спершу увійдіть як **carol**: вона стане адміном Open WebUI (блок 5). Паролі лежать у `deploy/keycloak/.env`.
6. Налаштування адміна, один раз: Admin Panel, Settings, Models, «Knowledge base». Встановіть Visibility **Public**. Відкрийте **Features** (так v0.13.5 називає Capabilities) і вимкніть усі перемикачі, передусім **Builtin Tools**; перемикачі переставляються після кліку, тож дивіться перед кожним. Натисніть **Save & Update**.
7. Вийдіть, увійдіть як **alice**, виберіть «Knowledge base» і спитайте «When does the release freeze start?». З'являється текст, потім **Sources** з `release-freeze`. Поставте наступне питання, «Which incidents may still be deployed during it?». Відповідь називає severity 1 або 2, з тим самим джерелом.
8. Спитайте як alice «What does VPN error 4031 mean?». Перевірте, що назва джерела показує `vpn-access (all staff)` зі звичайними дужками, а не набрана як формула і не як `&#40;all staff&#41;` (перевірка M09-T07, яку залишили для цього екрана; проходить вона завдяки «Кроку 9, продовження»).
9. Увійдіть як **bob** і спитайте про release freeze: «The documents do not contain enough to answer this.» Спитайте про VPN error 4031: відповідь із цитуванням.
10. Порахуйте виклики: у терміналі `make api` два ходи чату дають рівно два рядки `"message": "answer stream started"`. Жодних викликів для назви чи тегів.
11. Приватність: у carol в Admin Panel, Users немає способу потрапити в чати alice; прототип перевірив те саме через API Open WebUI, який відповів 401. В alice поділитися чатом не пропонується або не вдається.

Якщо чат показує «This parameter is not supported», Builtin Tools досі ввімкнені (блок 4). Якщо alice не бачить моделі, Visibility не Public (блок 5). Якщо вхід падає зі сторінкою помилки, перегляньте `docker logs knowledge-service-open-webui-open-webui-1` на предмет виклику токенів: бракує зворотного каналу (крок 4).

Вартість одного Question: один виклик ембединга (близько 10 токенів) і два виклики `gpt-5.4-mini` (Answer, потім перевірка підтримки), кожен приблизно 400 вхідних і 60–80 вихідних токенів. Це значно менше цента за Question.

## Крок 11 — Документація

**Крок із програмуванням** (документація).

**Простими словами:** Запишіть порядок запуску, мережеві імена й налаштування адміна туди, де їх шукають оператори, і оновіть модель загроз тепер, коли Open WebUI існує.

| Файл | Зміна |
|---|---|
| `docs/operations.md` | Новий розділ «Local Open WebUI»: порядок запуску, таблиця мережевих імен із блоку 3, налаштування адміна з блоків 4 і 5, приватні чати з блоку 7, логи, відомі обмеження |
| `docs/architecture.md` | Один абзац про `service.create_service` після «Domain values, settings, the database runtime, and the HTTP application stay at the top level.» |
| `docs/threat-model.md` | Рядок точки входу Open WebUI; рядок Keycloak більше не каже «later»; речення «no production entry point» тепер називають `create_service`; обмеження зворотного каналу для Open WebUI розв'язано; нове обмеження про власну копію чатів в Open WebUI |
| `README.md` | П'ять нових цілей `make` і вказівка на розділ в operations |

Додайте цей розділ у кінець `docs/operations.md`:

```markdown
## Local Open WebUI

Open WebUI (`deploy/open-webui/compose.yaml`, v0.13.5 pinned by digest)
is only a client. Users sign in through Keycloak, and every chat goes to
the API's OpenAI-compatible adapter with that user's own access token, so
the API decides who may read what, as for any other client. Start in this
order:

1. `make keycloak-up`, which also creates the Docker network Open WebUI joins.
2. `make demo-db`: a separate `knowledge_service_demo` database, migrated,
   with the demo corpus in `deploy/open-webui/demo-corpus/` loaded and
   embedded (a fraction of a cent of OpenAI embeddings).
3. `make api`: the API on `127.0.0.1:8000`.
4. `make open-webui-up`, then open `http://localhost:3300` and choose
   "Continue with Keycloak". Port 3300 must be free: it is the realm's one
   redirect URI.

| Caller | Address | Why this name |
|---|---|---|
| Browser to Open WebUI | `http://localhost:3300` | Published on 127.0.0.1 only; the realm's redirect URI and web origin |
| Browser to Keycloak | `http://localhost:8180` | The issuer every token names, and the login page |
| Open WebUI to Keycloak | `http://keycloak:8080` on `knowledge-service-keycloak_default` | Discovery, token, keys, and user info; `KC_HOSTNAME_BACKCHANNEL_DYNAMIC` answers server calls on the address they used, while the issuer stays `localhost:8180` |
| Open WebUI to the API | `http://host.docker.internal:8000/openai/v1` | The API runs on the host |
| API to Keycloak | `http://localhost:8180` | Discovery and signing keys for that issuer |

Admin setup, once per new Open WebUI volume:

1. Sign in first as carol: the first account Open WebUI creates becomes
   its own admin. That role is Open WebUI's, not the service's.
2. Admin Panel, Settings, Models, "Knowledge base": set Visibility to
   Public, or users who are not Open WebUI admins see no model.
3. In the same screen, open "Features" (Open WebUI's name for the model's
   capabilities) and turn every switch off, "Builtin Tools" above all, then
   choose "Save & Update". With Builtin Tools on, a saved chat sends Open WebUI's own
   tools in `tools`, and the adapter refuses the chat with
   `unsupported_parameter`. Open WebUI caches its model list, so a change
   here shows from the next chat after the list is reloaded.

Background model calls (titles, tags, follow-ups, autocomplete, query
generation), Ollama, web search, password login, and downloads are off in
the Compose file. So are the admin's access to other users' chats, the
admin export, and sharing: a chat holds Answers, and an Answer holds
Document text that only its asker's grants allowed. A user can still
download their own chats. The file sets these; `ENABLE_PERSISTENT_CONFIG=false` makes the file win over
saved settings. Model visibility and capabilities live in Open WebUI's
database, so `make open-webui-reset` means doing the admin setup again.
Open WebUI keeps each user's Keycloak tokens encrypted with
`WEBUI_SECRET_KEY` (`deploy/open-webui/.env`, generated, Git-ignored) and
refreshes the access token before it expires.

`make api` runs uvicorn without its access log, because telemetry would
redact every access line to nothing; each Question is logged as
`answer stream started` and recorded as a `question.asked` audit event.

Known limits: on Linux, `host.docker.internal` does not reach an API bound
to 127.0.0.1; with the API down, a chat shows "Model '' was not found";
an Open WebUI admin can turn Builtin Tools back on, which breaks chats but
reads nothing; the demo corpus is embedded by `make demo-db`, not by the
worker.
```

Додайте після «at the top level.» у розділі «Code layout» файлу `docs/architecture.md`:

```markdown
`service.create_service` is the composition root, the
only code that picks real implementations: it refuses to start without
`KNOWLEDGE_SERVICE_OIDC_ISSUER` or a model key, sends every log line,
uvicorn's included, through `configure_telemetry`, and gives `create_app`
the `OidcVerifier` for that issuer, the `AnswerStreamer` with
`VectorEvidenceSource` (OpenAI embeddings), `OpenAIAnswerModel`,
`ModelSupportJudge`, `CurrentCitations`, and `DatabaseAuditTrail`, the
database-backed stores, and a readiness check that runs `SELECT 1` within
two seconds. Clients open on first use, so the process starts while a
dependency is down, and close on shutdown. `make api` serves it with
`uvicorn --factory`.
```

У `docs/threat-model.md` замініть рядок `| Open WebUI | Users | M09-T08 |` на:

```markdown
| Open WebUI, `http://localhost:3300` | Users | Local only (M09-T08), bound to 127.0.0.1. Signs users in through Keycloak's `open-webui` client with S256 PKCE and no local passwords, and sends each chat to the compatible adapter with the signed-in user's own Keycloak access token (`system_oauth`), never a shared key, so the API checks identity, role, and grants as for any client. Keeps those tokens encrypted with a generated key and refreshes them. Its own admin role (the first account) manages Open WebUI's settings; admin access to other users' chats, admin export, and chat sharing are off, because a chat holds Answers that only its asker's grants allowed. Background model calls, tools, web search, and downloads are off |
```

Перевірка: `make docs-check` проходить.

## Крок 12 — Перевірки, навмисна поломка й свідчення

**У цьому кроці програмування немає.**

Запустіть перевірки: `make format-check`, `make lint`, `make typecheck`, `make test-unit`, потім `make test-integration` із запущеними Keycloak і Redis. Очікувано: юніт-тестів 3942 або більше, усе зелене.

Навмисна поломка. У `deploy/open-webui/compose.yaml` змініть `"auth_type": "system_oauth"` на `"auth_type": "bearer"`. Запустіть `uv run pytest tests/test_open_webui_config.py -q`: падає рівно `test_each_chat_carries_the_signed_in_users_own_token`. Поверніть як було. Якщо хочете побачити справжній збій, знову ввімкніть Builtin Tools в екрані адміна й надішліть одне повідомлення: «This parameter is not supported». Потім знову вимкніть.

Інваріант для свідчення: Open WebUI — лише клієнт. Кожен чат доходить до API з власним токеном Keycloak того, хто увійшов, і лише API вирішує, що цьому користувачу можна читати. Очікуваний збій без нього: одні облікові дані на всіх (блок 2). Повтори: Open WebUI не повторює чат, що впав, користувач надсилає його знову; API теж не повторює виклик моделі (M06). Авторизацією володіє API, а не видимість моделей в Open WebUI.

Що спростувало б дизайн:

- Чат, запит якого дійшов до API з токеном, що не належить тому, хто увійшов.
- Bob, що читає сторінку release-freeze через будь-яку функцію Open WebUI.
- Фоновий виклик моделі в лозі API після того, як `ENABLE_*` вимкнено.
- Нова версія Open WebUI, що прибирає `system_oauth` або починає надсилати інші поля: адаптер відкидав би кожен чат, і саме закріплений дайджест не дає цьому статися непомітно.

Запишіть свідчення в `docs/evidence/M09-T08-integrate-open-webui.md`: що ви запускали, результати кроку 10, поломку, вартість, відомі обмеження нижче й рефлексію.

## Відомі обмеження

- Налаштування адміна (Visibility і Capabilities) живуть у базі Open WebUI, а не у файлі. Після `make open-webui-reset` їх доведеться робити знову, і адмін Open WebUI може їх скасувати.
- API працює на хості. На Linux `host.docker.internal` не досягає API, прив'язаного до 127.0.0.1. API в контейнері — це M12-T03.
- Ембединги демокорпусу робить `make demo-db`, а не воркер; жодна задача воркера ще не робить ембединги для нових Chunks.
- Коли API вимкнено, Open WebUI показує «Model '' was not found».
- Open WebUI тримає власну копію чатів, зокрема Answers, поза правилами зберігання й видалення сервісу. Користувач може завантажити власні; адмін Open WebUI може знову ввімкнути поширення для користувачів в екранах адміна.

## Чекліст завершення

- [ ] `create_service` збирає API з налаштувань і відмовляється стартувати без видавця чи ключа моделі.
- [ ] `make api` його запускає; `/health/ready` готовий, а `/openai/v1/models` без токена дає 401.
- [ ] Keycloak відповідає на запити сервер-сервер на `keycloak:8080` і досі називає видавцем `localhost:8180`.
- [ ] `make demo-db` завантажує демокорпус і робить ембединги; другий запуск каже `unchanged`.
- [ ] Open WebUI працює із закріпленого образу на `127.0.0.1:3300`, пускає лише через Keycloak і надсилає власний токен користувача.
- [ ] Налаштування адміна зроблено: модель Public, кожна Capability вимкнена.
- [ ] Alice отримує стримінгову відповідь із Sources, і наступне питання працює.
- [ ] Bob отримує відмову для сторінки engineering і відповідь із цитуванням для публічної.
- [ ] Два ходи чату дають рівно два рядки `answer stream started`.
- [ ] Carol не може відкрити чати alice, і ніхто не може поділитися чатом.
- [ ] Нові тести проходять: 7 + 30 юніт, 11 інтеграційних. Усі перевірки зелені.
- [ ] Навмисна поломка завалила рівно один тест і її скасовано.
- [ ] `docs/operations.md`, `docs/architecture.md`, `docs/threat-model.md` і `README.md` оновлено, і `make docs-check` проходить.
- [ ] Свідчення записано, з рефлексією вашими словами.

## Питання для рефлексії

1. Alice натискає «надіслати» й бачить повну відповідь із джерелами. Що ще може піти не так після цього моменту, чого не помітять ні вона, ні Open WebUI? Подумайте про копію чату, яку тримає Open WebUI (блок 7), і про доступ, відкликаний хвилиною пізніше.
2. Припустімо, адміністратор прибирає alice з `/engineering` у Keycloak, поки її сесія в Open WebUI відкрита. Її наступне питання йде з токеном, який Open WebUI оновив. Чи буде в цьому токені й далі `/engineering`, і коли зміна дійде до API? До чого тут 5-хвилинний строк життя токена?
3. Якби ви оновили Open WebUI до новішого образу і він почав надсилати нове поле в кожному чаті, який тест вам про це сказав би і коли: до того, як помітять користувачі, чи після? Що б ви додали, щоб дізнатися першим?
4. Чому ми вимкнули інструменти Open WebUI в його екрані адміна, а не дали адаптеру приймати й ігнорувати `tools`? Що обіцяла б користувачу Answer, якби поле мовчки ігнорувалося?

Поділіться своєю реалізацією або виводом помилок, і я перегляну це крок за кроком.
