# M09-T10 — Обмеження частоти запитів за перевіреною особою

Англійська версія, яка є джерелом правди: [M09-T10-apply-identity-aware-rate-limits.md](M09-T10-apply-identity-aware-rate-limits.md)

Завдання: [M09-T10 — Apply identity-aware rate limits](../curriculum/milestones/M09-product-interfaces/M09-T10-apply-identity-aware-rate-limits.md)

## Що ви зробите

Цей урок обмежує швидкість запитів, які коштують грошей або щось змінюють. Зараз один User з дійсним токеном може надсилати Questions так швидко, як крутиться цикл його скрипта. Кожне Question платить за embeddings і за один-два виклики моделі. Після уроку кожен User має власний запас на кожну операцію. Запас зберігається в Redis, і запит понад запас отримує відмову ще до будь-якої роботи.

Конкретний приклад. alice запускає скрипт, який о 10:00:00 надсилає шість Questions:

```text
POST /v1/questions  x5 at 10:00:00   -> each one runs (200, an Answer streams)
POST /v1/questions  #6 at 10:00:00   -> 429 rate_limited, Retry-After: 6
                                        no body read, no model call
POST /v1/questions  at 10:00:06      -> runs: one more Question every 6 seconds
POST /v1/questions  as bob at 10:00:00 -> runs: bob has his own allowance
POST /v1/questions  as alice with "X-User-ID: <bob>" -> still alice's allowance: 429
Redis is down       -> 503 dependency_unavailable, Retry-After: 5; nothing runs
```

Цей урок містить програмування. Кроки 2–8 змінюють код або тести. Крок 1 — читання, крок 9 — документація, крок 10 — запуск перевірок.

| Що просить завдання | Де це зроблено |
|---|---|
| Обмежити Questions | Блоки 1 і 5; кроки 2 і 5 (`/v1/questions` і адаптер chat completions) |
| Обмежити дорогі адміністративні дії | Блок 5; крок 5 (Sources, синхронізації, retry і cancel для Job) |
| Обмежити агентні процеси | Блок 5: агентів ще немає; кожна Operation вже має ліміт, і тест падає для будь-якого нового маршруту запису без перевірки |
| За перевіреною особою та операцією | Блок 2; кроки 2 і 7 |
| Безпечна поведінка, коли Redis не відповідає | Блок 4; кроки 2, 5 і 8 |
| Тести з керованим годинником: пачки, відновлення, ліміти за ролями, жодної підміни особи | Блок 6; кроки 3, 4 і 7 |
| Справжня інфраструктура там, де перевіряють її поведінку | Кроки 4 і 8 (Redis, а також Keycloak разом із Redis) |
| Пояснити, що спростувало б цей дизайн | Питання для роздумів |

Терміни, без яких не обійтися:

- **Обмеження частоти** (rate limit): правило, скільки запитів один абонент може зробити за певний час. Як турнікет, що пропускає кілька людей одразу, а далі по одному раз на кілька секунд.
- **Запас** (allowance): скільки ще має один User для однієї операції прямо зараз. Кожен запит витрачає одиницю, час її поповнює.
- **Пачка** (burst): скільки запитів уміщає повний запас, тобто скільки може пройти одразу після паузи. Для Questions це 5.
- **Інтервал** (interval): за скільки часу поповнюється один запит. Для Questions це 6 секунд.
- **GCRA** (generic cell rate algorithm): спосіб, яким урок відстежує запас. На кожну пару «User і операція» зберігається одне число: момент, коли запас знову буде повним.
- **Lua-скрипт** (Lua script): маленька програма, яку Redis виконує в собі як один крок. Поки вона працює, ніщо інше не торкається Redis. Leases з M08 уже використовують два такі скрипти.
- **Відмовляти при збої** (fail closed): якщо ліміт неможливо перевірити, запит відхиляють. Протилежне, **пропускати при збої** (fail open), пропускає запит без перевірки.

## Перед початком

Ці блоки пояснюють кожне рішення, на яке спирається код: що ламається без нього і чому виправлення працює. Прочитайте їх перед кроками. Кожен крок посилається на свій блок.

### 1. Одне число на запас: «повний о»

Сервіс має знати для alice і Questions, чи може вона поставити ще одне просто зараз. Якщо зберігати список часів її недавніх запитів, він ростиме з кожним запитом. GCRA зберігає натомість одне число: момент, коли запас знову стане повним. Назвемо його **«повний о»** (full-at).

Кожен дозволений запит відсуває «повний о» на один інтервал (6 секунд) пізніше. Запит відхиляють, коли «повний о» опинився б більш ніж на цілу пачку (5 × 6 = 30 секунд) попереду від «зараз». Ось скрипт alice о 10:00:00 і ще дві спроби:

| Час | Запит | «Повний о» до | «Повний о», якщо дозволити | Дозволено, якщо зараз ≥ цього мінус 30 с | Результат | Збережено після |
|---|---|---|---|---|---|---|
| 10:00:00 | 1 | немає (читається як «зараз») | 10:00:06 | 09:59:36 | виконується | 10:00:06 |
| 10:00:00 | 2 | 10:00:06 | 10:00:12 | 09:59:42 | виконується | 10:00:12 |
| 10:00:00 | 3 | 10:00:12 | 10:00:18 | 09:59:48 | виконується | 10:00:18 |
| 10:00:00 | 4 | 10:00:18 | 10:00:24 | 09:59:54 | виконується | 10:00:24 |
| 10:00:00 | 5 | 10:00:24 | 10:00:30 | 10:00:00 | виконується | 10:00:30 |
| 10:00:00 | 6 | 10:00:30 | 10:00:36 | 10:00:06 | 429, чекати 6 с | 10:00:30 (без змін) |
| 10:00:06 | 7 | 10:00:30 | 10:00:36 | 10:00:06 | виконується | 10:00:36 |
| 10:00:07 | 8 | 10:00:36 | 10:00:42 | 10:00:12 | 429, чекати 5 с | 10:00:36 (без змін) |

Прихований базовий факт: **відхилений запит нічого не зберігає.** Якби відмови теж відсували «повний о», скрипт, що безперервно стукає, заблокував би свого User назавжди. Очікування у відповіді 429 дорівнює рівно «дозволено з» мінус «зараз». Тож `Retry-After` каже клієнтові, коли повернутися. Його округлюють угору до цілих секунд, і він ніколи не дорівнює 0.

З цього одного числа випливають ще два правила. Збережений «повний о» у минулому означає «повний зараз», тому довга пауза поповнює лише одну пачку, не більше. А Redis може видалити ключ у мить, коли «повний о» минає: тоді ключ і так означав би «повний». Тож User, який нічого не робить, нічого по собі не залишає.

У коді це функція `decide` у `rate_limits.py`. Вона бере збережене значення, поточний час у мілісекундах і ліміт, а повертає рішення і значення для збереження.

Побутова картинка: паркомат, що показує «оплачено до». Кожна монета відсуває «оплачено до» на фіксований час, і паркомат не бере монет, коли «оплачено до» вже більш ніж на 30 хвилин попереду.

### 2. Запас належить перевіреному User, а не тому, що каже запит

Конкретна ситуація: Open WebUI працює в одному контейнері, тож чат кожного користувача приходить в API з тієї самої IP-адреси. Ліміт за IP посадив би alice, bob і carol на один спільний запас, і один активний користувач блокував би всіх інших. Ліміт за заголовком на кшталт `X-User-ID` або `X-Forwarded-For` ще гірший. alice пише в заголовок ID bob і витрачає його запас, або щоразу надсилає нове вигадане значення і взагалі не має обмежень.

Що робимо ми: ключ у Redis будується лише з операції та ID User, який доводить токен. Це той самий User ID, яким уже користується весь сервіс: `user_id_for(issuer, sub)`, UUID, виведений з issuer і subject токена.

```text
knowledge-service.v1:rate:ask_questions:3f6c...-....-....-....-............
                          ^ operation    ^ verified User ID (from iss + sub)
```

Прихований базовий факт: **два токени однієї людини мають один спільний запас.** Нове входження дає alice новий рядок токена, можливо з іншими групами, але той самий issuer і subject. Отже, той самий User ID і той самий ключ. Повторний вхід нічого не скидає. `rate_key` також відхиляє звичайний рядок там, де має бути `Operation` або `UserId`. Тож claim, прочитаний прямо з токена, ніколи випадково не стане ключем.

Шкода сьогодні без цього: модель загроз має рядок «A Question floods the model to run up cost», і єдиний захист там — бюджети на один потік. Кожен окремий потік обмежений, але кількість потоків — ні.

### 3. Рішення ухвалюється всередині Redis за один крок

Конкретна ситуація: у production за балансувальником працюють два процеси API. alice витратила 4 зі своїх 5 Questions. Її скрипт надсилає запити 5 і 6 одночасно, і вони потрапляють у різні процеси. Припустімо, кожен процес читав би значення, вирішував у Python і записував назад:

| Мить | Процес API A | Процес API B | У Redis |
|---|---|---|---|
| t1 | `GET` «повний о»: 10:00:24 | | 10:00:24 |
| t2 | | `GET` «повний о»: 10:00:24 | 10:00:24 |
| t3 | вирішує «дозволено», `SET` 10:00:30 | | 10:00:30 |
| t4 | | вирішує «дозволено», `SET` 10:00:30 | 10:00:30 |

Обидва запити виконалися, тож alice отримала 6 Questions за пачки в 5. Redis врахував лише один із них. Якщо надіслати 50 запитів одночасно, у ту саму шпарину проскочить набагато більше.

Прихований базовий факт: **Redis виконує по одному скрипту за раз, від початку до кінця.** Lua-скрипт, який читає, вирішує і записує, — це один крок. Між його `GET` і `SET` ніщо не може втрутитися. Той самий прийом використовує `leases.py`, щоб продовжити lease, лише якщо в ньому досі правильний токен.

Виправлення, було і стало:

```text
was (two round trips):   GET key  ->  decide in Python  ->  SET key
became (one step):       EVAL _DECIDE 1 key now interval burst skew
                         inside Redis: GET, compare, SET ... PX ...
```

`_DECIDE` — це `decide`, написана ще раз мовою Lua. Дві копії одного правила можуть розійтися. Тому інтеграційний тест подає обом ту саму випадкову послідовність моментів часу і вимагає щоразу однакової відповіді. Інший тест надсилає 50 запитів одночасно і вимагає, щоб пройшли рівно 5.

Побутова картинка: один касир, який перевіряє вільні місця і видає квиток, перш ніж повернутися до наступної людини. А не два касири, які читають ту саму схему залу.

### 4. Коли Redis не відповідає, запит відхиляють

Конкретна ситуація: Redis перезапускається на 20 секунд, поки працює скрипт alice. Обмежувач (limiter) не може прочитати її запас. Є два варіанти:

| Варіант | Що отримує скрипт alice під час збою | Чого це коштує |
|---|---|---|
| Пропускати при збої | Кожне Question виконується, без обмежень | Кожне платить моделі; ліміт зникає саме тоді, коли цього ніхто не бачить |
| Відмовляти при збої | 503 `dependency_unavailable`, `Retry-After: 5` | Обмежені маршрути стоять 20 секунд для всіх |

Ми відмовляємо. Завдання просить «безпечної» поведінки при збої, а загроза, на яку відповідає урок, — це витрата грошей. Маршрути читання (`GET`) ніколи не звертаються до Redis, тож вони працюють далі.

Прихований базовий факт: **клієнт Redis без таймауту може чекати вічно.** Звичайний клієнт redis-py чекає стільки, скільки дозволяє операційна система, коли Redis живий, але завис. `lease_client` з M08 уже створює клієнтів «одна спроба з обмеженням часу». Сервіс створює такий клієнт з пів секунди на з'єднання і на кожну відповідь. Тож завислий Redis коштує кожному обмеженому запиту щонайбільше близько пів секунди до відповіді 503.

Кожен спосіб, у який Redis може не відповісти, стає однією типізованою помилкою, `RateLimitsUnavailable`:

| Збій | Що кидає redis-py | Стає |
|---|---|---|
| На порту ніхто не слухає | `ConnectionError` | `RateLimitsUnavailable`, потім 503 |
| Redis відповідає надто повільно | `TimeoutError` | `RateLimitsUnavailable`, потім 503 |
| З'єднання рветься посеред відповіді | `OSError` | `RateLimitsUnavailable`, потім 503 |
| Щось на порту відповідає сміттям | `ValueError` під час розбору | `RateLimitsUnavailable`, потім 503 |
| Відповідь, якої `_DECIDE` не могла дати (інша форма, задовге очікування) | нічого: наша власна перевірка | `RateLimitsUnavailable`, потім 503 |

Два останні рядки знайшло змагальне рев'ю прототипу. До виправлення відповідь-сміття давала звичайну 500 замість 503.

### 5. Які запити рахуються і в якому порядку йдуть перевірки

**Які запити рахуються.** Кожен обслуговуваний маршрут, що щось змінює або витрачає гроші. У цьому API це кожен маршрут, який не є `GET`:

| Operation (роль) | Обмежені маршрути | Ліміт |
|---|---|---|
| `ask_questions` (user) | `POST /v1/questions`, `POST /openai/v1/chat/completions` | 5 одразу, далі 1 кожні 6 с |
| `manage_own_conversations` (user) | видалити Conversation, оцінити Answer або зняти оцінку | 30 одразу, далі 1 щосекунди |
| `configure_sources` (content-manager) | зареєструвати, змінити, увімкнути, вимкнути Source | 10 одразу, далі 1 кожні 6 с |
| `start_synchronization_runs` (content-manager) | запустити синхронізацію | 3 одразу, далі 1 кожні 20 с |
| `recover_jobs` (administrator) | retry або cancel для Job | 10 одразу, далі 1 кожні 6 с |
| `run_paid_evaluation` (evaluator) | ще не обслуговується (M10-T11) | 1 одразу, далі 1 кожні 10 хвилин |
| решта три | ще не обслуговуються | 10 одразу, далі 1 кожні 6 с |

Маршрути читання не обмежені. `GET /v1/jobs/{job_id}` content manager опитує, поки триває синхронізація. Якби опитування ділило запас із `start_synchronization_runs`, то стеження за синхронізацією не давало б запустити наступну. Читання обмежене розміром сторінок і не викликає модель.

Це **ліміти за ролями** (role-specific limits): кожна Operation належить рівно одній ролі, тож кожен ліміт — це ліміт тієї ролі. Людина з двома ролями має два окремі запаси. Витративши Questions, вона не зачіпає зміни Sources.

**Агентні процеси.** Агентів і агентних маршрутів ще немає: вони з'являться в M11. Дві речі гарантують, що їх обмежать із першого дня. `LIMITS` мусить мати запис для кожної `Operation`, і тест падає, якщо запису бракує. Інший тест обходить кожен обслуговуваний маршрут не-`GET` в `api_routes.ROUTES` і падає, якщо маршрут не відповідає 429, коли обмежувач каже «ні».

**Порядок перевірок:**

```text
token -> role -> allowance -> ID and body -> the work
 401      403      429          422/413/404    200/204/...
```

Кожна позиція має причину:

- **Після токена**, бо ключ потребує перевіреного User ID. У запиту без токена немає кого рахувати.
- **Після ролі**, щоб абонент без ролі не витрачав запасу і не діставався Redis. Content manager, який помилково викликає `/v1/questions`, щоразу отримує 403, а не 429 після п'яти спроб.
- **Перед ID і тілом**, щоб відхилений абонент нічого не коштував: не розбирається тіло на 64 KiB, не читається рядок з бази, не пишеться рядок аудиту. Це закриває відоме обмеження M09-T09: кожна відхилена оцінка писала один рядок аудиту `denied`, «with no limit until M09-T10». Тепер це щонайбільше 30 одразу і один на секунду на User.

Прихований базовий факт: **запас витрачається, коли запит допущено, а не коли він вдався.** Question, яке потім не вдалося через збій моделі, або оцінка, що відповіла 404, усе одно рахуються. Якби невдачі повертали запас, скрипт зі зламаними запитами працював би без обмежень.

У коді три перевірки робить один допоміжний метод: `permit(request, operation)` усередині `create_app`. Кожен обмежений нативний маршрут викликає його замість `authenticate` плюс `require`. OpenAI-сумісний адаптер відповідає у форматі помилок OpenAI. Тому він робить ті самі перевірки через `compatible_caller(request, limited=True)`, який повертає відмову, а не кидає її.

### 6. Годинник дає API, тож тести можуть його рухати

Конкретна ситуація: завдання просить «тестів з керованим годинником». Тест, що справді чекає 6 секунд на поповнення, повільний і нестабільний. Тому обмежувач не читає час сам. Він отримує `clock`, функцію, що повертає мілісекунди від 1970 року. Production передає `wall_clock`. Тести передають об'єкт, чий `now` вони рухають вручну.

Тому Lua-скрипт отримує `now` як аргумент і не питає в Redis його власного часу. Кожен процес API читає свій системний годинник, і ці годинники можуть розходитися на кілька мілісекунд. Звідси правило:

- Годинник, що поспішає на d секунд, пропускає приблизно d ÷ інтервал зайвих запитів. Із синхронізованими серверами d — це мілісекунди, тож це нічого не означає.
- Годинник, що стрибає назад, не повинен створювати ні вічного блокування, ні безкоштовного скидання. Збережений «повний о», що попереду щонайбільше на пачку плюс одну хвилину (`CLOCK_SKEW_MS`), обробляється звичайно: запит чекає. Значення ще далі попереду не може походити з жодного нашого годинника. Воно означає, що годинник далеко стрибнув назад, або хтось записав ключ вручну без терміну життя. Таке значення читається як «повний», як відсутній ключ, і перезаписується з терміном життя. Без цього правила один підкинутий ключ без терміну заблокував би свого User назавжди. Це знайшло змагальне рев'ю.

Побутова картинка: секундомір у руках судді, а не годинник на руці кожного гравця. У тестах суддя — це тест.

### 7. У production ліміти обов'язкові; тести можуть їх не мати

`create_app` отримує новий параметр, `rate_limiter`. Понад 50 наявних тестів викликають `create_app` для речей, які не мають стосунку до лімітів. Тому там `None` означає «без лімітів», і ці тести не змінюються. Production цим шляхом ніколи не йде. `create_service`, єдине місце, що збирає справжній застосунок, відмовляється стартувати без `KNOWLEDGE_SERVICE_REDIS_URL` і завжди передає `RedisRateLimiter`. Модульний тест перевіряє саме це. Інтеграційний тест входить як справжній користувач Keycloak alice і отримує 429 від справжнього Redis.

`make api` тепер передає адресу локального Redis, тож перед ним запустіть `make redis-up`.

### Відомі обмеження

- Ліміт рахує запити, а не токени чи гроші. Денний бюджет токенів або вартості на User ще попереду.
- Запити, що не пройшли автентифікацію, не обмежені. Кожен коштує одну перевірку токена, а оновлення ключів уже обмежене одним разом на 30 секунд.
- Збій Redis зупиняє кожен обмежений маршрут з відповіддю 503, доки Redis не відповість, а `/health/ready` досі перевіряє лише базу даних.
- Запас витрачається при допуску, тож невдалі запити рахуються (блок 5).
- Розбіжність годинників між процесами API трохи зсуває ліміт (блок 6).

## Крок 1 — Прочитати й передбачити

**Без програмування на цьому кроці.** Ви читаєте код, який змінює урок, і записуєте три передбачення. Передбачення зроблять тести наступних кроків осмисленими для вас.

Прочитайте в такому порядку:

- `src/knowledge_service/leases.py`: `lease_client` (обмежені за часом виклики Redis) і два Lua-скрипти. Ваш обмежувач повторно використовує обидві ідеї.
- `src/knowledge_service/roles.py`: `Operation` і `PERMISSIONS`. Ваші ліміти прив'язані до `Operation`.
- `src/knowledge_service/app.py`: `admit`, `authenticate`, `compatible_caller` і маршрути, що викликають `require(caller.roles, ...)`. Зверніть увагу: зараз маршрути `GET` і не-`GET` виглядають однаково.
- `src/knowledge_service/errors.py`: `FailureKind.DEPENDENCY` відповідає 503 з `Retry-After: 5`. Саме так відповідатиме збій Redis.

Запишіть відповіді, перш ніж іти далі:

1. Пачка 5, інтервал 6 секунд. alice надсилає 5 Questions о 10:00:00 і одне о 10:00:04. Який `Retry-After` отримає шосте? (Відповідь: 2. «Повний о» — 10:00:30, тож дозволено з 10:00:06.)
2. Content manager десять разів надсилає `POST /v1/questions`. Який статус він отримує щоразу, і чи бачить Redis хоч один запит? (Відповідь: щоразу 403; Redis не бачить жодного.)
3. Який наявний тестовий файл упаде першим, коли ви додасте 429 до OpenAPI-документації маршрутів? (Відповідь: `tests/test_api_routes.py`, його таблиця `ROUTE_ERRORS`.)

**Перевірка:** для кожного з чотирьох файлів ви можете назвати функцію, яку змінюватимете або використаєте.

## Крок 2 — Написати модуль лімітів

**Крок з програмуванням.** Створіть `src/knowledge_service/rate_limits.py`.

**Простими словами:** цей файл і є обмеженням частоти. Він перелічує, скільки місця має кожна операція, і містить одне правило, що вирішує: «дозволено зараз» чи «зачекай стільки». Тут же те саме правило, записане для Redis. І невеликий об'єкт, який питає Redis і перетворює будь-який збій або дивну відповідь на одну зрозумілу помилку «недоступно».

| Частина | Що містить або робить |
|---|---|
| `CLOCK_SKEW_MS` | Одна хвилина: наскільки можуть розходитися два годинники API (блок 6) |
| `Clock`, `wall_clock` | Годинник як мілісекунди від 1970 року; тести передають свій (блок 6) |
| `RateLimit` | Пачка й інтервал, перевірені на розумні межі |
| `LIMITS` | Один `RateLimit` на кожну `Operation`, лише для читання (блок 5) |
| `RateDecision`, `Step` | «Дозволено» або «відмова, повтори через»; плюс значення для збереження |
| `decide` | GCRA у Python (блок 1) з правилом далекого майбутнього (блок 6) |
| `_DECIDE` | Те саме правило в Lua, яке Redis виконує одним кроком (блок 3) |
| `RateLimitsUnavailable` | Єдина помилка для «рішення ухвалити не вдалося» (блок 4) |
| `RateLimiter` | Інтерфейс, від якого залежить `create_app`: `check(operation, user_id)` |
| `rate_key` | Ключ Redis лише з `Operation` і `UserId` (блок 2) |
| `RedisRateLimiter`, `checked_reply` | Виконує `_DECIDE`; будь-який збій або неможлива відповідь стає `RateLimitsUnavailable` |

Увесь файл:

```python
"""Rate limits: how often one User may run one costly operation.

Each User has one allowance per Operation, kept in Redis under a key built
only from the verified User ID and the Operation, so nothing a client sends
can choose or share another allowance. An allowance is a burst of requests
that refills at a steady pace: the generic cell rate algorithm (GCRA), which
stores one number per key, the time at which the allowance is full again.

A limit is a hint about cost, never business state (ADR 0011). When Redis
does not answer, the limiter raises `RateLimitsUnavailable` and the request
is refused: a Redis outage must not turn into unlimited paid work.
"""

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import timedelta
from types import MappingProxyType
from typing import Final, Protocol, cast

import redis
import redis.asyncio

from knowledge_service.identifiers import UserId
from knowledge_service.roles import Operation

NAMESPACE: Final = "knowledge-service.v1:rate:"
# How far apart the clocks of two API processes may be. A stored time
# further ahead than a full burst plus this cannot come from a clock here.
CLOCK_SKEW_MS: Final = 60_000

# Milliseconds since the Unix epoch. Every API process reads the same wall
# clock, so they agree on one allowance; tests pass their own.
Clock = Callable[[], int]


def wall_clock() -> int:
    return time.time_ns() // 1_000_000


@dataclass(frozen=True, slots=True)
class RateLimit:
    """`burst` requests at once, then one more each `interval`."""

    burst: int
    interval: timedelta

    def __post_init__(self) -> None:
        if type(self.burst) is not int or not 1 <= self.burst <= 1_000:
            raise ValueError("a burst is 1 to 1,000 requests")
        if type(self.interval) is not timedelta or not (
            timedelta(milliseconds=1) <= self.interval <= timedelta(days=1)
        ):
            raise ValueError("an interval is 1 millisecond to 1 day")

    @property
    def interval_ms(self) -> int:
        return self.interval // timedelta(milliseconds=1)


# One allowance per User and Operation. Operations belong to exactly one
# role, so each limit is that role's. Every Operation has a limit, so an
# entry point added later is limited the day it exists.
LIMITS: Mapping[Operation, RateLimit] = MappingProxyType(
    {
        # Each Question pays for embeddings and one or two model calls.
        Operation.ASK_QUESTIONS: RateLimit(5, timedelta(seconds=6)),
        Operation.MANAGE_OWN_CONVERSATIONS: RateLimit(30, timedelta(seconds=1)),
        Operation.CONFIGURE_SOURCES: RateLimit(10, timedelta(seconds=6)),
        # A synchronization reads a whole Source and embeds what changed.
        Operation.START_SYNCHRONIZATION_RUNS: RateLimit(3, timedelta(seconds=20)),
        Operation.RECOVER_JOBS: RateLimit(10, timedelta(seconds=6)),
        Operation.MANAGE_EVALUATION_DATASETS: RateLimit(10, timedelta(seconds=6)),
        # A paid evaluation asks the model hundreds of times.
        Operation.RUN_PAID_EVALUATION: RateLimit(1, timedelta(minutes=10)),
        Operation.MANAGE_POLICY: RateLimit(10, timedelta(seconds=6)),
        Operation.MANAGE_OPERATIONAL_CONFIGURATION: RateLimit(10, timedelta(seconds=6)),
    }
)


@dataclass(frozen=True, slots=True)
class RateDecision:
    """Whether a request may run now; if not, how long until one may."""

    allowed: bool
    retry_after: timedelta = timedelta(0)


@dataclass(frozen=True, slots=True)
class Step:
    """One decision and the full-again time stored after it."""

    decision: RateDecision
    full_at_ms: int | None


def decide(full_at_ms: int | None, now_ms: int, limit: RateLimit) -> Step:
    """GCRA: allow while the allowance is not yet used up.

    `full_at_ms` is when the allowance would be full again; None or a time
    already past means it is full now. Each allowed request moves that time
    one interval later; a request is refused while it would be more than a
    burst's worth of intervals ahead. `_DECIDE` below is the same steps in
    Redis, and the integration tests compare the two.

    No allowed request ever stores a time more than one burst ahead of its
    clock. A stored time more than `CLOCK_SKEW_MS` further ahead comes from a
    clock that jumped back or from a value nobody here wrote, so it is read
    as full, as a missing one is: otherwise it could lock its User out for as
    long as it says.
    """
    interval = limit.interval_ms
    furthest = now_ms + limit.burst * interval + CLOCK_SKEW_MS
    if full_at_ms is None or full_at_ms > furthest:
        start = now_ms
    else:
        start = max(full_at_ms, now_ms)
    full_at = start + interval
    allowed_from = full_at - limit.burst * interval
    if now_ms < allowed_from:
        wait = timedelta(milliseconds=allowed_from - now_ms)
        # A refused request uses nothing: the stored time stays as it was.
        return Step(RateDecision(allowed=False, retry_after=wait), full_at_ms)
    return Step(RateDecision(allowed=True), full_at)


# `decide` as one Redis step, so two API processes can never both take the
# last request of one allowance. The key expires when the allowance is full
# again, so idle Users leave nothing behind. A value that is not a number,
# or one further ahead than `decide` allows, is read as full, as a missing
# key is.
_DECIDE: Final = """
local now = tonumber(ARGV[1])
local interval = tonumber(ARGV[2])
local burst = tonumber(ARGV[3])
local skew = tonumber(ARGV[4])
local start = tonumber(redis.call('get', KEYS[1]))
if start == nil or start > now + burst * interval + skew or start < now then
    start = now
end
local full_at = start + interval
local allowed_from = full_at - burst * interval
if now < allowed_from then
    return {0, allowed_from - now}
end
redis.call('set', KEYS[1], string.format('%d', full_at), 'PX', full_at - now)
return {1, 0}
"""


class RateLimitsUnavailable(RuntimeError):
    """Redis did not answer, so no decision was made."""


class RateLimiter(Protocol):
    """Decides whether one User may run one Operation now."""

    async def check(self, operation: Operation, user_id: UserId) -> RateDecision:
        """The decision; an allowed request has used one of the allowance."""
        ...


def rate_key(operation: Operation, user_id: UserId) -> str:
    """The Redis key of one User's allowance for one Operation."""
    if type(operation) is not Operation:
        raise TypeError("the operation must be an Operation")
    if type(user_id) is not UserId:
        raise TypeError("the user must be a UserId")
    return f"{NAMESPACE}{operation.value}:{user_id.serialize()}"


@dataclass(frozen=True, slots=True)
class RedisRateLimiter:
    """Allowances as Redis keys, decided by `_DECIDE` in one step."""

    client: redis.asyncio.Redis
    limits: Mapping[Operation, RateLimit] = LIMITS
    clock: Clock = wall_clock

    async def check(self, operation: Operation, user_id: UserId) -> RateDecision:
        key = rate_key(operation, user_id)
        limit = self.limits[operation]
        now = self.clock()
        if type(now) is not int or now < 0:
            raise ValueError("the clock must give whole milliseconds since 1970")
        try:
            # redis-py types eval loosely; `_DECIDE` returns two integers.
            result = await self.client.eval(  # pyright: ignore[reportUnknownMemberType]
                _DECIDE,
                1,
                key,
                str(now),
                str(limit.interval_ms),
                str(limit.burst),
                str(CLOCK_SKEW_MS),
            )
        except (redis.RedisError, OSError, ValueError) as error:
            # ValueError: redis-py could not parse what came back.
            raise RateLimitsUnavailable(
                "the rate limit store did not answer"
            ) from error
        return checked_reply(result, limit)


def checked_reply(reply: object, limit: RateLimit) -> RateDecision:
    """The decision `_DECIDE` returned, or RateLimitsUnavailable for any other reply.

    A refusal never waits longer than a full burst and the clock skew, so a
    longer wait, like a reply of another shape, did not come from `_DECIDE`.
    """
    if type(reply) is not list or len(cast(list[object], reply)) != 2:
        raise RateLimitsUnavailable("the rate limit store gave an unexpected reply")
    allowed, wait_ms = cast(list[object], reply)
    if type(allowed) is not int or type(wait_ms) is not int:
        raise RateLimitsUnavailable("the rate limit store gave an unexpected reply")
    if allowed == 1 and wait_ms == 0:
        return RateDecision(allowed=True)
    longest = limit.burst * limit.interval_ms + CLOCK_SKEW_MS
    if allowed == 0 and 0 < wait_ms <= longest:
        return RateDecision(allowed=False, retry_after=timedelta(milliseconds=wait_ms))
    raise RateLimitsUnavailable("the rate limit store gave an unexpected reply")
```

Примітки до частин, які легко прочитати неправильно:

- `decide` порівнює через `<`, а не `<=`. Рівно в момент «дозволено з» запит виконується. Тому запит 5 о 10:00:00 у блоці 1 проходить.
- У Lua `string.format('%d', full_at)` зберігає час як цілі цифри, ті самі цілі мілісекунди, з якими працює `decide`. Тож `redis-cli GET` показує зрозуміле число.
- `PX full_at - now` — це час життя ключа в мілісекундах: ключ зникає, коли запас знову повний (блок 1).
- `checked_reply` навмисно не приймає `True` як число: `type(...) is int` хибне для `bool`, тоді як `isinstance` прийняв би його.

**Перевірка:** `.venv/bin/python -c "from knowledge_service.rate_limits import LIMITS; print(len(LIMITS))"` друкує `9`.

## Крок 3 — Перевірити арифметику з годинником під вашим контролем

**Крок з програмуванням.** Створіть `tests/test_rate_limits.py`.

**Простими словами:** ці тести запускають саме правило на вигаданих моментах часу, тож вони миттєві й не потребують Redis. Вони показують, що пачка проходить, а наступний запит чекає. Що запас поповнюється по одному інтервалу. Що довга пауза поповнює лише одну пачку. І що відмови нічого не витрачають. Тест на випадкових даних перевіряє, що жоден відрізок часу не пропускає більше, ніж дозволяє ліміт. Також тести доводять, що зламана або дивна відповідь Redis стає «недоступно», а не аварією.

| Тест | Що доводить |
|---|---|
| `test_a_burst_is_allowed_at_once_and_the_next_request_waits` | пачка, потім очікування рівно одного інтервалу |
| `test_a_refused_request_uses_nothing` | безперервні спроби не відсувають очікування |
| `test_the_allowance_refills_one_request_per_interval` | відновлення з точністю до мілісекунди |
| `test_a_long_quiet_period_refills_only_one_burst` | запас не накопичується |
| `test_a_clock_that_goes_back_within_the_skew_grants_nothing_extra` | блок 6, звичайна розбіжність |
| `test_a_stored_time_beyond_a_full_burst_is_read_as_full` | блок 6, підкинуте або далеко відскочене значення |
| `test_no_window_ever_holds_more_than_a_burst_plus_its_refills` | тест властивості на випадкових моментах |
| `test_every_operation_has_a_limit`, `test_the_documented_limits_hold` | блок 5; числа, які обіцяє модель загроз |
| `test_a_reply_decide_could_not_give_is_unavailable` і наступний | блок 4, неможливі відповіді |
| `test_a_store_that_does_not_answer_is_unavailable` | блок 4, кожен збій клієнта |

Тест властивості потребує одного речення пояснення. Hypothesis генерує випадкові пачки, інтервали й проміжки між запитами. Для кожної пари дозволених запитів кількість дозволених між ними не може перевищувати пачку плюс поповнення, що вміщаються між їхніми моментами. Якби `decide` колись пропустила зайвий запит, Hypothesis знайшла б і спростила приклад, що падає.

```python
"""The rate limit arithmetic and its keys, with a clock the tests control."""

from datetime import timedelta

import pytest
import redis
from hypothesis import given
from hypothesis import strategies as st

from knowledge_service.identifiers import UserId
from knowledge_service.identity.context import user_id_for
from knowledge_service.rate_limits import (
    CLOCK_SKEW_MS,
    LIMITS,
    NAMESPACE,
    RateDecision,
    RateLimit,
    RateLimitsUnavailable,
    RedisRateLimiter,
    decide,
    rate_key,
)
from knowledge_service.roles import Operation

THREE_PER_SECOND = RateLimit(3, timedelta(seconds=1))
ALICE = user_id_for("https://issuer.example", "alice")
START = 1_800_000_000_000


def run(limit: RateLimit, times: list[int]) -> list[RateDecision]:
    """Each decision in turn, keeping what an allowed request stores."""
    stored: int | None = None
    decisions: list[RateDecision] = []
    for now in times:
        step = decide(stored, now, limit)
        stored = step.full_at_ms
        decisions.append(step.decision)
    return decisions


def allowed(decisions: list[RateDecision]) -> list[bool]:
    return [decision.allowed for decision in decisions]


def test_a_burst_is_allowed_at_once_and_the_next_request_waits() -> None:
    decisions = run(THREE_PER_SECOND, [START] * 4)

    assert allowed(decisions) == [True, True, True, False]
    assert decisions[3].retry_after == timedelta(seconds=1)


def test_a_refused_request_uses_nothing() -> None:
    decisions = run(THREE_PER_SECOND, [START] * 3 + [START + 400] * 5)

    assert allowed(decisions) == [True] * 3 + [False] * 5
    assert {d.retry_after for d in decisions[3:]} == {timedelta(milliseconds=600)}


def test_the_allowance_refills_one_request_per_interval() -> None:
    times = [START] * 3 + [START + 999, START + 1_000, START + 1_000, START + 2_000]

    assert allowed(run(THREE_PER_SECOND, times)) == [
        True,
        True,
        True,
        False,
        True,
        False,
        True,
    ]


def test_a_long_quiet_period_refills_only_one_burst() -> None:
    times = [START] + [START + 3_600_000] * 4

    assert allowed(run(THREE_PER_SECOND, times)) == [True, True, True, True, False]


def test_a_clock_that_goes_back_within_the_skew_grants_nothing_extra() -> None:
    times = [START] * 3 + [START - CLOCK_SKEW_MS] * 3

    assert allowed(run(THREE_PER_SECOND, times)) == [True] * 3 + [False] * 3


def test_a_stored_time_beyond_a_full_burst_is_read_as_full() -> None:
    # Only a clock that jumped back, or a value nobody here wrote, puts it there.
    beyond = START + 3_000 + CLOCK_SKEW_MS + 1
    step = decide(beyond, START, THREE_PER_SECOND)

    assert step.decision.allowed
    assert step.full_at_ms == START + 1_000


@given(
    burst=st.integers(1, 10),
    interval=st.integers(1, 5_000),
    gaps=st.lists(st.integers(0, 5_000), max_size=200),
)
def test_no_window_ever_holds_more_than_a_burst_plus_its_refills(
    burst: int, interval: int, gaps: list[int]
) -> None:
    limit = RateLimit(burst, timedelta(milliseconds=interval))
    times: list[int] = []
    now = START
    for gap in gaps:
        now += gap
        times.append(now)
    decisions = run(limit, times)
    passed = [t for t, d in zip(times, decisions, strict=True) if d.allowed]

    for i, first in enumerate(passed):
        for j in range(i, len(passed)):
            refills = (passed[j] - first) // interval
            assert j - i + 1 <= burst + refills


def test_every_operation_has_a_limit() -> None:
    assert set(LIMITS) == set(Operation)


def test_the_documented_limits_hold() -> None:
    # docs/threat-model.md promises these numbers for Questions.
    assert LIMITS[Operation.ASK_QUESTIONS] == RateLimit(5, timedelta(seconds=6))
    assert LIMITS[Operation.MANAGE_OWN_CONVERSATIONS] == RateLimit(
        30, timedelta(seconds=1)
    )


def test_a_question_has_less_room_than_managing_conversations() -> None:
    questions = LIMITS[Operation.ASK_QUESTIONS]
    conversations = LIMITS[Operation.MANAGE_OWN_CONVERSATIONS]

    assert questions.burst < conversations.burst
    assert questions.interval > conversations.interval


@pytest.mark.parametrize(
    ("burst", "interval"),
    [
        (0, timedelta(seconds=1)),
        (1_001, timedelta(seconds=1)),
        (True, timedelta(seconds=1)),
        (1, timedelta(0)),
        (1, timedelta(microseconds=999)),
        (1, timedelta(days=2)),
    ],
)
def test_a_limit_outside_its_bounds_is_refused(burst: int, interval: timedelta) -> None:
    with pytest.raises(ValueError, match=r"(burst|interval)"):
        RateLimit(burst, interval)


def test_the_key_names_only_the_operation_and_the_verified_user() -> None:
    key = rate_key(Operation.ASK_QUESTIONS, ALICE)

    assert key == f"{NAMESPACE}ask_questions:{ALICE.serialize()}"


def test_the_key_takes_no_plain_strings() -> None:
    with pytest.raises(TypeError):
        rate_key("ask_questions", ALICE)  # pyright: ignore[reportArgumentType]
    with pytest.raises(TypeError):
        rate_key(Operation.ASK_QUESTIONS, "alice")  # pyright: ignore[reportArgumentType]


class Unreachable:
    """A Redis client whose every call fails as a lost connection does."""

    def __init__(self, error: Exception) -> None:
        self.error = error

    async def eval(self, *args: object) -> object:
        raise self.error


@pytest.mark.parametrize(
    "error",
    [
        redis.ConnectionError("down"),
        redis.TimeoutError("slow"),
        OSError("reset"),
        ValueError("invalid literal for int()"),
    ],
)
async def test_a_store_that_does_not_answer_is_unavailable(error: Exception) -> None:
    limiter = RedisRateLimiter(Unreachable(error), clock=lambda: START)  # pyright: ignore[reportArgumentType]

    with pytest.raises(RateLimitsUnavailable):
        await limiter.check(Operation.ASK_QUESTIONS, ALICE)


class Replying:
    """A Redis client that answers every call with `reply`."""

    def __init__(self, reply: object) -> None:
        self.reply = reply

    async def eval(self, *args: object) -> object:
        return self.reply


@pytest.mark.parametrize(
    "reply",
    [
        None,
        b"OK",
        [1],
        [1, 0, 0],
        [1, 5],
        [0, 0],
        [0, -1],
        [0, 3_000 + CLOCK_SKEW_MS + 1],
        [0, 10**20],
        [2, 0],
        ["1", "0"],
        [True, 0],
    ],
    ids=repr,
)
async def test_a_reply_decide_could_not_give_is_unavailable(reply: object) -> None:
    limiter = RedisRateLimiter(
        Replying(reply),  # pyright: ignore[reportArgumentType]
        limits=dict.fromkeys(Operation, THREE_PER_SECOND),
        clock=lambda: START,
    )

    with pytest.raises(RateLimitsUnavailable):
        await limiter.check(Operation.ASK_QUESTIONS, ALICE)


@pytest.mark.parametrize(
    ("reply", "decision"),
    [
        ([1, 0], RateDecision(allowed=True)),
        ([0, 1], RateDecision(False, timedelta(milliseconds=1))),
        ([0, 3_000], RateDecision(False, timedelta(seconds=3))),
        ([0, 3_000 + CLOCK_SKEW_MS], RateDecision(False, timedelta(seconds=63))),
    ],
)
async def test_a_reply_decide_could_give_is_its_decision(
    reply: object, decision: RateDecision
) -> None:
    limiter = RedisRateLimiter(
        Replying(reply),  # pyright: ignore[reportArgumentType]
        limits=dict.fromkeys(Operation, THREE_PER_SECOND),
        clock=lambda: START,
    )

    assert await limiter.check(Operation.ASK_QUESTIONS, ALICE) == decision


async def test_a_clock_that_is_not_whole_milliseconds_is_refused() -> None:
    limiter = RedisRateLimiter(Unreachable(OSError()), clock=lambda: 1.5)  # pyright: ignore[reportArgumentType]

    with pytest.raises(ValueError, match="clock"):
        await limiter.check(Operation.ASK_QUESTIONS, ALICE)


def test_user_ids_are_the_identifier_type() -> None:
    assert type(ALICE) is UserId
```

**Перевірка:** `.venv/bin/python -m pytest -q tests/test_rate_limits.py` проходить, 40 тестів.

## Крок 4 — Довести, що Redis вирішує так само й за один крок

**Крок з програмуванням.** Створіть `tests/test_rate_limits_integration.py`.

**Простими словами:** ці тести запускають Lua-копію правила в справжньому Redis і порівнюють її з правилом у Python на сотнях випадкових моментів. Вони також надсилають 50 запитів в одну мить і вимагають, щоб пройшла рівно одна пачка. Вони перевіряють, що ключ зникає, коли запас знову повний. Що дивне або підкинуте значення нікого не блокує. І що Redis, який не працює, дає «недоступно», а не «без обмежень».

Тести використовують базу 15 у Redis через `KNOWLEDGE_SERVICE_TEST_REDIS_URL`, як і тести leases. Кожен тест бере нового випадкового User, тож запуски ніколи не бачать ключів один одного.

```python
"""Rate limits against a real Redis: the same decisions, in one step each."""

import asyncio
import os
import random
import socket
import uuid
from collections.abc import AsyncIterator
from datetime import timedelta

import pytest
import redis.asyncio

from knowledge_service.identifiers import UserId
from knowledge_service.identity.context import user_id_for
from knowledge_service.leases import lease_client
from knowledge_service.rate_limits import (
    RateLimit,
    RateLimitsUnavailable,
    RedisRateLimiter,
    decide,
    rate_key,
)
from knowledge_service.roles import Operation

pytestmark = pytest.mark.integration

REDIS_URL_ENV = "KNOWLEDGE_SERVICE_TEST_REDIS_URL"
ASK = Operation.ASK_QUESTIONS
START = 1_800_000_000_000


class Clock:
    """Milliseconds since 1970 that move only when a test moves them."""

    def __init__(self) -> None:
        self.now = START

    def __call__(self) -> int:
        return self.now


@pytest.fixture
def redis_url() -> str:
    configured = os.environ.get(REDIS_URL_ENV)
    if not configured:
        pytest.skip(f"set {REDIS_URL_ENV} to a disposable Redis server")
    return configured


@pytest.fixture
async def client(redis_url: str) -> AsyncIterator[redis.asyncio.Redis]:
    connection = lease_client(redis_url)
    try:
        yield connection
    finally:
        await connection.aclose()


def someone() -> UserId:
    return user_id_for("https://issuer.example", f"test-{uuid.uuid4().hex}")


def limiter(
    client: redis.asyncio.Redis, clock: Clock, limit: RateLimit
) -> RedisRateLimiter:
    return RedisRateLimiter(client, limits=dict.fromkeys(Operation, limit), clock=clock)


async def test_redis_decides_exactly_as_the_python_steps(
    client: redis.asyncio.Redis,
) -> None:
    rng = random.Random(1103)  # noqa: S311 - a seeded, reproducible scenario
    for _ in range(20):
        limit = RateLimit(
            rng.randint(1, 6), timedelta(milliseconds=rng.randint(1, 900))
        )
        clock = Clock()
        limits = limiter(client, clock, limit)
        user = someone()
        stored: int | None = None
        for _ in range(60):
            clock.now += rng.choice(
                [0, 0, 1, rng.randint(0, 2_000), -rng.randint(0, 500)]
            )
            expected = decide(stored, clock.now, limit)
            stored = expected.full_at_ms

            actual = await limits.check(ASK, user)

            assert actual == expected.decision


async def test_a_planted_far_future_value_never_locks_a_user_out(
    client: redis.asyncio.Redis,
) -> None:
    limits = limiter(client, Clock(), RateLimit(2, timedelta(seconds=10)))
    user = someone()
    # No expiry, as a value written by hand would have.
    await client.set(rate_key(ASK, user), str(START + 10**12))

    decision = await limits.check(ASK, user)

    assert decision.allowed
    assert 0 < await client.pttl(rate_key(ASK, user)) <= 10_000


async def test_many_requests_at_once_take_exactly_one_burst(
    client: redis.asyncio.Redis,
) -> None:
    limits = limiter(client, Clock(), RateLimit(5, timedelta(seconds=10)))
    user = someone()

    decisions = await asyncio.gather(*(limits.check(ASK, user) for _ in range(50)))

    assert sum(decision.allowed for decision in decisions) == 5


async def test_each_user_and_operation_has_its_own_allowance(
    client: redis.asyncio.Redis,
) -> None:
    limits = limiter(client, Clock(), RateLimit(1, timedelta(seconds=10)))
    alice, bob = someone(), someone()

    first = await limits.check(ASK, alice)
    again = await limits.check(ASK, alice)
    other_user = await limits.check(ASK, bob)
    other_operation = await limits.check(Operation.RECOVER_JOBS, alice)

    assert [first.allowed, again.allowed] == [True, False]
    assert other_user.allowed
    assert other_operation.allowed


async def test_the_key_lives_until_the_allowance_is_full_again(
    client: redis.asyncio.Redis,
) -> None:
    limits = limiter(client, Clock(), RateLimit(3, timedelta(seconds=10)))
    user = someone()

    for _ in range(2):
        await limits.check(ASK, user)

    ttl = await client.pttl(rate_key(ASK, user))
    assert 19_000 < ttl <= 20_000


async def test_a_value_that_is_not_a_number_is_read_as_full(
    client: redis.asyncio.Redis,
) -> None:
    limits = limiter(client, Clock(), RateLimit(2, timedelta(seconds=10)))
    user = someone()
    await client.set(rate_key(ASK, user), "not a number", px=60_000)

    decisions = [await limits.check(ASK, user) for _ in range(3)]

    assert [d.allowed for d in decisions] == [True, True, False]


def closed_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


async def test_a_redis_that_is_down_is_unavailable_not_unlimited() -> None:
    client = lease_client(f"redis://127.0.0.1:{closed_port()}/0")
    try:
        limits = limiter(client, Clock(), RateLimit(1, timedelta(seconds=1)))
        with pytest.raises(RateLimitsUnavailable):
            await limits.check(ASK, someone())
    finally:
        await client.aclose()
```

**Перевірка:**

```text
make redis-up
KNOWLEDGE_SERVICE_TEST_REDIS_URL=redis://127.0.0.1:6380/15 \
  .venv/bin/python -m pytest -q -m integration tests/test_rate_limits_integration.py
```

Очікуйте 7 passed. Без змінної вони пропускаються (skip), а це не успіх.

## Крок 5 — Перевіряти запас у застосунку

**Крок з програмуванням.** Відредагуйте `src/knowledge_service/app.py`.

**Простими словами:** кожен маршрут, що щось змінює або витрачає гроші, тепер питатиме: «чи є в цієї людини ще місце для цієї операції?». Питатиме одразу після того, як дізнається, хто це і чи можна йому це робити. І до того, як прочитає з запиту будь-що інше. «Ні» стає відповіддю 429, яка каже, скільки секунд чекати. Обмежувач, що не може відповісти, стає відповіддю 503. Адаптер chat completions робить те саме й відповідає у форматі помилок OpenAI.

| Зміна | Де | Навіщо |
|---|---|---|
| імпорти `math`, `timedelta`, `RateLimiter`, `RateLimitsUnavailable` | початок файлу | використовуються нижче |
| виняток `_RateLimited` | поруч із `_BodyTooLarge` | виносить відмову з маршруту, як і інші |
| `rate_limited_refusal` | після `ANSWERING_UNAVAILABLE` | 429 `rate_limited` з `Retry-After`, округленим угору, щонайменше 1 |
| параметр `rate_limiter` | сигнатура й docstring `create_app` | блок 7 |
| `permit` і `over_limit`; `admit` викликає `permit` | усередині `create_app` | три перевірки по черзі (блок 5); відмова при збої (блок 4) |
| обробник для `_RateLimited` | поруч з іншими обробниками | нативний формат помилки |
| `compatible_caller(..., limited=...)` | адаптер OpenAI | той самий порядок, формат OpenAI |
| 8 маршрутів викликають `permit` | кожен обмежений нативний маршрут | блок 5 |
| `429` в `error_responses(...)` | декоратори тих самих маршрутів | OpenAPI це документує |

**5a. Імпорти.** Змініть імпорт `datetime`, додайте `math` і новий модуль:

```python
import logging
import math
import re
```

```python
from datetime import UTC, datetime, timedelta
```

```python
from knowledge_service.persistence.sources import SourceRecord
from knowledge_service.rate_limits import RateLimiter, RateLimitsUnavailable
from knowledge_service.roles import Operation, PermissionDenied, require
```

**5b. Виняток і 429.** Після `class _BodyTooLarge`:

```python
class _RateLimited(Exception):
    def __init__(self, refusal: Refusal) -> None:
        self.refusal = refusal
```

Після `ANSWERING_UNAVAILABLE = Refusal(...)`:

```python
def rate_limited_refusal(retry_after: timedelta) -> Refusal:
    """429 with the whole seconds until the caller's next request may run."""
    seconds = max(1, math.ceil(retry_after.total_seconds()))
    return Refusal(
        429,
        "rate_limited",
        "Too many requests for this operation; try again later",
        {"Retry-After": str(seconds)},
    )
```

`Retry-After` приймає цілі секунди. Очікування 5,001 секунди має дати 6. Якщо сказати 5, клієнт повернеться зарано й знову отримає відмову.

**5c. Параметр.** Додайте його останнім у сигнатуру `create_app` і доповніть docstring:

```python
    compatible_model: CompatibleModel | None = None,
    rate_limiter: RateLimiter | None = None,
) -> FastAPI:
    """The HTTP application.

    Every `/v1` endpoint needs a bearer token and the role that permits its
    operation: without an `authenticator` they answer 503, and the reader or
    owner is only ever the one in the context it returns. Every endpoint
    that changes something or spends money also asks `rate_limiter` whether
    the caller has room for one more; without one nothing is limited, which
    only tests use: `create_service` always passes one.
    """
```

**5d. `permit` і `over_limit`.** Замініть тіло `admit` і додайте два допоміжні методи одразу після нього:

```python
        caller = await permit(request, operation)
        return caller, await read_question(request)

    async def permit(request: Request, operation: Operation) -> Caller:
        """The caller, their permission, then their allowance, in that order.

        The allowance is the verified User's, so nothing in the request can
        choose or share another; a caller without the role uses none.
        """
        caller = await authenticate(request)
        require(caller.roles, operation)
        refusal = await over_limit(caller, operation)
        if refusal is not None:
            raise _RateLimited(refusal)
        return caller

    async def over_limit(caller: Caller, operation: Operation) -> Refusal | None:
        """None while the caller has room; a refusal when they have none.

        A limit that cannot be checked refuses the request: a Redis outage
        must not turn into unlimited paid work.
        """
        if rate_limiter is None:
            return None
        try:
            decision = await rate_limiter.check(operation, caller.reader.user_id)
        except RateLimitsUnavailable:
            logger.warning("rate limits unavailable: %s", operation)
            return failure_refusal(FailureKind.DEPENDENCY)
        if decision.allowed:
            return None
        logger.info("request rate limited: %s", operation)
        return rate_limited_refusal(decision.retry_after)
```

`over_limit` повертає відмову, а не кидає її, бо адаптер OpenAI має відповісти на неї в іншому форматі (5f). Рядки логу називають лише операцію, ніколи User. Правила телеметрії в `docs/security.md` дозволяють назви й результати, але не особи.

**5e. Обробник.** Поруч із `body_too_large_handler`:

```python
    @app.exception_handler(_RateLimited)
    async def rate_limited_handler(
        request: Request, limited: _RateLimited
    ) -> JSONResponse:
        return native_error(limited.refusal, request_id_from(request))
```

**5f. Адаптер OpenAI.** Дайте `compatible_caller` прапорець `limited` і перевіряйте запас після ролі:

```python
    async def compatible_caller(
        request: Request, *, limited: bool = False
    ) -> Caller | Refusal:
        """Who, whether they may ask, and, if `limited`, whether they have room.

        The checks of the native routes, in their order. A refusal is
        returned rather than raised, so the adapter answers it in OpenAI's
        error shape.
        """
```

```python
        except PermissionDenied as denied:
            logger.info("request not permitted: %s", denied.operation)
            return FORBIDDEN
        if limited:
            refusal = await over_limit(caller, Operation.ASK_QUESTIONS)
            if refusal is not None:
                return refusal
        return caller
```

Лише chat completions передає `limited=True`. Список моделей лишається дешевим `GET`:

```python
        # Who, then whether they may, then whether they have room, then what
        # they send: the body is not read for a caller who may not ask.
        caller = await compatible_caller(request, limited=True)
```

**5g. Вісім нативних маршрутів.** У кожному з них замініть два рядки `caller = await authenticate(request)` і `require(caller.roles, Operation.X)` одним викликом `permit` і додайте `429` до `error_responses(...)` маршруту:

| Маршрут | Функція | Новий рядок |
|---|---|---|
| `DELETE /v1/conversations/{conversation_id}` | `delete_own_conversation` | `caller = await permit(request, Operation.MANAGE_OWN_CONVERSATIONS)` |
| `PUT .../feedback` | `rate_own_answer` | так само |
| `DELETE .../feedback` | `remove_own_rating` | так само |
| `POST /v1/jobs/{job_id}/retry` і `/cancel` | `decide` (спільна) | `caller = await permit(request, Operation.RECOVER_JOBS)` |
| `POST /v1/sources` | `register_source` | `caller = await permit(request, Operation.CONFIGURE_SOURCES)` |
| `PATCH /v1/sources/{source_id}` | `change_source` | так само |
| `POST .../enable` і `/disable` | `switch` (спільна) | так само |
| `POST /v1/sources/{source_id}/synchronizations` | `start_synchronization` | `caller = await permit(request, Operation.START_SYNCHRONIZATION_RUNS)` |

`/v1/questions` змінювати не треба: він уже йде через `admit`. Кожен маршрут `GET` залиште як є. Наприклад, видалення Conversation стає таким:

```python
    @app.delete(
        "/v1/conversations/{conversation_id}",
        status_code=204,
        responses=error_responses(429),
    )
    async def delete_own_conversation(
        request: Request, conversation_id: Identifier
    ) -> Response:
        # Who, then whether they may, then which Conversation: the ID is not
        # even parsed for a caller who may not delete Conversations.
        caller = await permit(request, Operation.MANAGE_OWN_CONVERSATIONS)
```

Зміни `error_responses` по маршрутах: `()` стає `(429)` для видалення Conversation. `(404, 413)` стає `(404, 413, 429)` для оцінки. `(404)` стає `(404, 429)` для зняття оцінки, enable і disable. `(404, 409)` стає `(404, 409, 429)` для retry, cancel і запуску синхронізації. `(409, 413)` стає `(409, 413, 429)` для реєстрації Source. `(404, 409, 413)` стає `(404, 409, 413, 429)` для його зміни.

**Перевірка:** `grep -c "await permit(" src/knowledge_service/app.py` друкує `9` (вісім маршрутів плюс `admit`). `.venv/bin/pyright src` показує 0 помилок.

## Крок 6 — Оновити задокументовані помилки

**Крок з програмуванням.** Відредагуйте `tests/test_api_routes.py`.

**Простими словами:** один наявний тест перелічує, маршрут за маршрутом, кожен статус помилки, який документує API. Ви щойно задокументували 429 ще на десяти маршрутах, тож список має це сказати. Інакше тест упаде, і це саме його робота.

Замініть таблицю `ROUTE_ERRORS` на:

```python
ROUTE_ERRORS = {
    ("POST", "/v1/questions"): {413, 429},
    ("DELETE", "/v1/conversations/{conversation_id}"): {429},
    (
        "PUT",
        "/v1/conversations/{conversation_id}/messages/{message_id}/feedback",
    ): {404, 413, 429},
    (
        "DELETE",
        "/v1/conversations/{conversation_id}/messages/{message_id}/feedback",
    ): {404, 429},
    ("GET", "/v1/jobs/{job_id}"): {404},
    ("GET", "/v1/job-decisions"): set[int](),
    ("POST", "/v1/jobs/{job_id}/retry"): {404, 409, 429},
    ("POST", "/v1/jobs/{job_id}/cancel"): {404, 409, 429},
    ("GET", "/v1/sources"): set[int](),
    ("POST", "/v1/sources"): {409, 413, 429},
    ("GET", "/v1/sources/{source_id}"): {404},
    ("PATCH", "/v1/sources/{source_id}"): {404, 409, 413, 429},
    ("POST", "/v1/sources/{source_id}/enable"): {404, 429},
    ("POST", "/v1/sources/{source_id}/disable"): {404, 429},
    ("POST", "/v1/sources/{source_id}/synchronizations"): {404, 409, 429},
    ("GET", "/v1/sources/{source_id}/synchronizations"): {404},
}
```

**Перевірка:** `.venv/bin/python -m pytest -q tests/test_api_routes.py` проходить.

## Крок 7 — Перевірити ліміти через HTTP

**Крок з програмуванням.** Створіть `tests/test_app_rate_limits.py`.

**Простими словами:** ці тести запускають справжній застосунок зі справжньою перевіркою токенів і обмежувачем-замінником. Замінник використовує те саме правило, що й Redis, на годиннику, який рухає тест. Тести надсилають справжні HTTP-запити й перевіряють, хто і коли отримує 429. Вони також доводять, що заголовки не можуть перенести запит на чужий запас. Що тіло відхиленого абонента ніколи не читається. І що обмежувач, який не може відповісти, зупиняє запит з відповіддю 503.

Замінники:

| Назва | Поводиться як |
|---|---|
| `Limits` | Redis, але в dict, з тим самим `decide` і з `now`, яке рухає тест |
| `Refusing` | обмежувач, у якого немає місця ні для кого; записує, про які операції його питали |
| `Down` | обмежувач, чий Redis не відповідає |

Токени беруться з `test_authorization_context.verified`, як і в інших тестах застосунку: alice (user), другий токен alice з іншими групами, bob, carol (content-manager), dave (administrator) і erin (user і content-manager).

| Група | Тести |
|---|---|
| Які маршрути рахуються (блок 5) | кожен обслуговуваний маршрут не-`GET` відповідає 429 при відмові й питає про свою Operation; жоден маршрут `GET` не питає; chat completions у форматі OpenAI; список моделей не обмежений |
| Пачки й відновлення (блок 1) | пачка, потім `Retry-After` в один інтервал; ще один запит після одного інтервалу; `Retry-After` округлюється вгору; тіло відхиленого запиту не читається |
| За ролями (блок 5) | Questions і зміни Sources у erin окремі; для запуску синхронізацій місця менше, ніж для питань; 401 або 403 не витрачає запасу |
| Жодної підміни (блок 2) | заголовки й query з іменем bob нічого не змінюють; інший токен alice ділить її запас |
| Redis не працює (блок 4) | 503 з `Retry-After: 5`, сховище не зачеплене; те саме у форматі OpenAI |

```python
"""Rate limits at the HTTP boundary: who is counted, for what, and when.

The app runs with the real `Authenticator` and a limiter that keeps its
allowances in a dict and decides with the same `decide` as Redis, on a
clock the tests move. Redis itself runs in `test_rate_limits_integration.py`.
"""

import math
from datetime import timedelta
from typing import Any

import httpx
import pytest

from knowledge_service.api_routes import ROUTES, Method, Route, RouteStatus
from knowledge_service.app import create_app, rate_limited_refusal
from knowledge_service.identifiers import UserId
from knowledge_service.identity.context import Authenticator, user_id_for
from knowledge_service.rate_limits import (
    LIMITS,
    RateDecision,
    RateLimitsUnavailable,
    decide,
)
from knowledge_service.roles import PERMISSIONS, ApplicationRole, Operation
from test_app_authentication import Deleting
from test_authorization_context import ALICE, ISSUER, POLICY, Verifier, verified

ID = "0190a3a0-0000-7000-8000-000000000016"
START = 1_800_000_000_000
CHAT = "/openai/v1/chat/completions"
ROLE_TOKENS = {
    ApplicationRole.USER: "alice-token",
    ApplicationRole.CONTENT_MANAGER: "manager-token",
    ApplicationRole.ADMINISTRATOR: "admin-token",
}
TOKENS = {
    "alice-token": verified(),
    "alice-other-token": verified(azp="open-webui", groups=["/sales"]),
    "bob-token": verified(sub="bob"),
    "manager-token": verified(sub="carol", realm_access={"roles": ["content-manager"]}),
    "admin-token": verified(sub="dave", realm_access={"roles": ["administrator"]}),
    "both-token": verified(
        sub="erin", realm_access={"roles": ["user", "content-manager"]}
    ),
}


class Limits:
    """Allowances in a dict, decided as Redis decides them."""

    def __init__(self) -> None:
        self.now = START
        self.stored: dict[tuple[Operation, UserId], int | None] = {}
        self.calls: list[tuple[Operation, UserId]] = []

    async def check(self, operation: Operation, user_id: UserId) -> RateDecision:
        self.calls.append((operation, user_id))
        key = (operation, user_id)
        step = decide(self.stored.get(key), self.now, LIMITS[operation])
        self.stored[key] = step.full_at_ms
        return step.decision

    def wait(self, operation: Operation) -> None:
        self.now += LIMITS[operation].interval_ms


class Refusing:
    """A limiter with no room for anyone, recording who it was asked about."""

    def __init__(self) -> None:
        self.calls: list[Operation] = []

    async def check(self, operation: Operation, user_id: UserId) -> RateDecision:
        self.calls.append(operation)
        return RateDecision(allowed=False, retry_after=LIMITS[operation].interval)


class Down:
    """A limiter whose Redis does not answer."""

    async def check(self, operation: Operation, user_id: UserId) -> RateDecision:
        raise RateLimitsUnavailable("down")


def app_with(limiter: Any, **parts: Any) -> Any:
    return create_app(
        authenticator=Authenticator(Verifier(TOKENS), POLICY),
        rate_limiter=limiter,
        **parts,
    )


async def call(
    app: Any, method: str, path: str, token: str | None, **extra: Any
) -> httpx.Response:
    headers = dict(extra.pop("headers", {}))
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://t"
    ) as http:
        return await http.request(method, path, headers=headers, **extra)


def served(route: Route) -> bool:
    return route.status is RouteStatus.SERVED


LIMITED = [r for r in ROUTES if served(r) and r.method is not Method.GET]
UNLIMITED = [r for r in ROUTES if served(r) and r.method is Method.GET]


def path_of(route: Route) -> str:
    path = route.path
    for name in ("conversation_id", "message_id", "job_id", "source_id"):
        path = path.replace("{" + name + "}", ID)
    return path


def token_for(operation: Operation) -> str:
    role = next(role for role, ops in PERMISSIONS.items() if operation in ops)
    return ROLE_TOKENS[role]


def ask(app: Any, bearer: str | None = "alice-token", **extra: Any) -> Any:
    return call(app, "POST", "/v1/questions", bearer, json={"text": "Why?"}, **extra)


# --- Which routes count ----------------------------------------------------------


@pytest.mark.parametrize("route", LIMITED, ids=lambda r: f"{r.method} {r.path}")
async def test_every_route_that_changes_or_spends_is_limited(route: Route) -> None:
    limiter = Refusing()

    response = await call(
        app_with(limiter), route.method, path_of(route), token_for(route.operation)
    )

    assert response.status_code == 429
    assert response.json()["code"] == "rate_limited"
    assert limiter.calls == [route.operation]


@pytest.mark.parametrize("route", UNLIMITED, ids=lambda r: f"{r.method} {r.path}")
async def test_reading_routes_are_not_limited(route: Route) -> None:
    limiter = Refusing()

    response = await call(
        app_with(limiter), route.method, path_of(route), token_for(route.operation)
    )

    assert response.status_code != 429
    assert limiter.calls == []


async def test_a_chat_completion_is_limited_as_a_question_in_openais_shape() -> None:
    limiter = Refusing()

    response = await call(app_with(limiter), "POST", CHAT, "alice-token", json={})

    assert response.status_code == 429
    assert response.json()["error"]["code"] == "rate_limited"
    assert response.headers["Retry-After"] == "6"
    assert "X-Request-ID" in response.headers
    assert limiter.calls == [Operation.ASK_QUESTIONS]


async def test_listing_models_is_not_limited() -> None:
    limiter = Refusing()

    response = await call(app_with(limiter), "GET", "/openai/v1/models", "alice-token")

    assert response.status_code == 200
    assert limiter.calls == []


# --- Bursts and recovery --------------------------------------------------------


async def test_a_burst_of_questions_then_a_wait_of_one_interval() -> None:
    app = app_with(Limits())
    burst = LIMITS[Operation.ASK_QUESTIONS].burst

    statuses = [(await ask(app)).status_code for _ in range(burst + 1)]
    refused = await ask(app)

    assert statuses[:burst] == [503] * burst  # no streamer: past the limit
    assert statuses[burst] == 429
    assert refused.headers["Retry-After"] == str(
        math.ceil(LIMITS[Operation.ASK_QUESTIONS].interval.total_seconds())
    )


async def test_after_one_interval_one_more_question_runs() -> None:
    limiter = Limits()
    app = app_with(limiter)
    for _ in range(LIMITS[Operation.ASK_QUESTIONS].burst):
        await ask(app)

    limiter.wait(Operation.ASK_QUESTIONS)
    first, second = await ask(app), await ask(app)

    assert [first.status_code, second.status_code] == [503, 429]


async def test_a_refused_body_is_never_read() -> None:
    app = app_with(Refusing())

    response = await call(
        app, "POST", "/v1/questions", "alice-token", content=b"{" * 100_000
    )

    assert response.status_code == 429


@pytest.mark.parametrize(
    ("wait_ms", "header"),
    [(1, "1"), (999, "1"), (1_000, "1"), (1_001, "2"), (5_001, "6")],
)
def test_retry_after_rounds_up_to_whole_seconds(wait_ms: int, header: str) -> None:
    refusal = rate_limited_refusal(timedelta(milliseconds=wait_ms))

    assert refusal.headers == {"Retry-After": header}


# --- Role-specific limits ---------------------------------------------------------


async def test_each_operation_has_its_own_allowance_for_the_same_person() -> None:
    app = app_with(Limits())
    for _ in range(LIMITS[Operation.ASK_QUESTIONS].burst):
        await ask(app, "both-token")

    question = await ask(app, "both-token")
    source = await call(app, "POST", f"/v1/sources/{ID}/disable", "both-token")

    assert question.status_code == 429
    assert source.status_code == 503  # no Source store: past the limit


async def test_starting_synchronizations_has_less_room_than_asking() -> None:
    app = app_with(Limits())
    path = f"/v1/sources/{ID}/synchronizations"
    sync_burst = LIMITS[Operation.START_SYNCHRONIZATION_RUNS].burst

    syncs = [
        (await call(app, "POST", path, "manager-token")).status_code
        for _ in range(sync_burst + 1)
    ]
    asks = [(await ask(app)).status_code for _ in range(sync_burst + 1)]

    assert syncs.count(429) == 1
    assert asks.count(429) == 0


async def test_a_caller_refused_by_role_or_token_uses_no_allowance() -> None:
    limiter = Limits()
    app = app_with(limiter)

    no_role = [(await ask(app, "manager-token")).status_code for _ in range(10)]
    no_token = [(await ask(app, None)).status_code for _ in range(10)]
    bad_token = [(await ask(app, "forged")).status_code for _ in range(10)]

    assert set(no_role) == {403}
    assert set(no_token) == {401}
    assert set(bad_token) == {401}
    assert limiter.calls == []


# --- No identity spoofing --------------------------------------------------------


async def test_the_allowance_is_the_verified_users_whatever_the_request_says() -> None:
    limiter = Limits()
    app = app_with(limiter)
    bob = str(user_id_for(ISSUER, "bob").value)
    spoof = {
        "X-User-ID": bob,
        "X-Forwarded-For": "203.0.113.9",
        "X-Real-IP": "203.0.113.9",
        "Forwarded": "for=203.0.113.9",
    }

    for _ in range(LIMITS[Operation.ASK_QUESTIONS].burst):
        await ask(app, headers=spoof, params={"user_id": bob})
    alice_again = await ask(app, headers={"X-User-ID": bob})
    bob_himself = await ask(app, "bob-token")

    assert alice_again.status_code == 429
    assert bob_himself.status_code == 503
    users = {user for _, user in limiter.calls}
    assert users == {user_id_for(ISSUER, ALICE), user_id_for(ISSUER, "bob")}


async def test_another_token_for_the_same_user_shares_the_allowance() -> None:
    app = app_with(Limits())
    for _ in range(LIMITS[Operation.ASK_QUESTIONS].burst):
        await ask(app, "alice-token")

    response = await ask(app, "alice-other-token")

    assert response.status_code == 429


# --- Redis down ----------------------------------------------------------------


async def test_limits_that_cannot_be_checked_refuse_and_change_nothing() -> None:
    store = Deleting()
    app = app_with(Down(), conversations=store)

    response = await call(app, "DELETE", f"/v1/conversations/{ID}", "alice-token")

    assert response.status_code == 503
    assert response.json()["code"] == "dependency_unavailable"
    assert response.headers["Retry-After"] == "5"
    assert store.calls == []


async def test_a_chat_completion_with_limits_down_is_refused_in_openais_shape() -> None:
    response = await call(app_with(Down()), "POST", CHAT, "alice-token", json={})

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "dependency_unavailable"
```

Дві деталі. Списки `LIMITED` і `UNLIMITED` будуються з `api_routes.ROUTES`, таблиці всіх маршрутів. Новий обслуговуваний маршрут запису, наприклад агентний маршрут у M11, перевіряється, щойно його внесли до таблиці. У тестах пачок запити, що проходять, відповідають 503, бо streamer чи сховище не передано. Це нормально: 503 означає «пройшов ліміт», і тестові треба лише відрізнити це від 429.

**Перевірка:** `.venv/bin/python -m pytest -q tests/test_app_rate_limits.py` проходить, 33 тести.

## Крок 8 — Підключити Redis до сервісу

**Крок з програмуванням.** Відредагуйте `src/knowledge_service/service.py`, `Makefile`, `tests/test_service.py` і `tests/test_service_integration.py`.

**Простими словами:** справжній сервіс тепер відмовляється стартувати без адреси Redis. Він створює клієнт Redis, який здається через пів секунди, передає застосунку обмежувач на цьому клієнті й закриває клієнт під час зупинки. `make api` передає адресу локального Redis. Тести сервісу перевіряють відмову і підключення, а один інтеграційний тест входить як справжній користувач Keycloak і зупиняється справжнім Redis.

**8a. `service.py`.** Імпорти:

```python
from knowledge_service.job_reporting import DatabaseJobReports
from knowledge_service.leases import lease_client
from knowledge_service.rate_limits import RedisRateLimiter
```

Константа поруч із `READINESS_TIMEOUT_SECONDS`:

```python
READINESS_TIMEOUT_SECONDS = 2.0
# A rate limit is checked before each costly request, so a Redis that hangs
# must refuse quickly rather than hold the request for seconds.
RATE_LIMIT_TIMEOUT_SECONDS = 0.5
```

Відмова, після перевірки ключа моделі:

```python
    if settings.redis_url is None:
        raise ServiceConfigurationError("KNOWLEDGE_SERVICE_REDIS_URL is required")
```

Клієнт, після `openai = AsyncOpenAI(...)`:

```python
    limits_redis = lease_client(
        settings.redis_url.get_secret_value(),
        connect_timeout_seconds=RATE_LIMIT_TIMEOUT_SECONDS,
        socket_timeout_seconds=RATE_LIMIT_TIMEOUT_SECONDS,
    )
```

Обмежувач, останнім у виклику `create_app(...)`:

```python
        compatible_model=settings.compatible_model(),
        rate_limiter=RedisRateLimiter(limits_redis),
    )
```

І в `lifespan` закрийте його після клієнта OpenAI:

```python
            await openai.close()
            await limits_redis.aclose()
```

`settings.redis_url` уже існує: worker читає його для черги. Це `SecretStr`, бо URL Redis може містити пароль, тож його розгортають лише тут.

**8b. `Makefile`.** У ціль `api` додайте URL Redis після рядка з issuer і вкажіть у довідці, що Redis має працювати:

```make
api: ## Serve the API on 127.0.0.1:8000 against the demo database (needs redis-up)
```

```make
	KNOWLEDGE_SERVICE_REDIS_URL="$${KNOWLEDGE_SERVICE_REDIS_URL:-$(LOCAL_REDIS_URL)}" \
```

`LOCAL_REDIS_URL` уже визначено для worker як `redis://127.0.0.1:6380/0`.

**8c. `tests/test_service.py`.** Кожен тест там збирає сервіс через допоміжну функцію `settings()`, яка тепер має містити URL Redis. На порту 1 ніхто не слухає, як і для бази та issuer, які вона вже використовує:

```python
UNREACHABLE_REDIS = "redis://127.0.0.1:1/0"
```

```python
        "redis_url": SecretStr(UNREACHABLE_REDIS),
```

Додайте імпорти й два тести після `test_the_service_refuses_to_start_without_a_model_key`:

```python
from knowledge_service import service
from knowledge_service.rate_limits import RedisRateLimiter
```

```python
def test_the_service_refuses_to_start_without_redis() -> None:
    # Without Redis there is nowhere to keep rate limits.
    with pytest.raises(ServiceConfigurationError, match="REDIS_URL"):
        create_service(settings(redis_url=None))


def test_the_service_keeps_rate_limits_in_redis(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    parts: dict[str, Any] = {}

    def capture(**given: Any) -> FastAPI:
        parts.update(given)
        return FastAPI()

    monkeypatch.setattr(service, "create_app", capture)
    create_service(settings())

    assert type(parts["rate_limiter"]) is RedisRateLimiter
```

Другий тест на мить підміняє `create_app`, щоб побачити, що йому передає `create_service`. Без нього видалення рядка `rate_limiter=` пройшло б усі інші тести, бо `None` означає «без лімітів» (блок 7).

**8d. `tests/test_service_integration.py`.** Його фікстура `service` збирає справжній сервіс і тепер відмовилася б стартувати. Дайте їй тестовий Redis через нову фікстуру, яка також прибирає старі ключі лімітів. Тож запуск одразу після іншого починає з повними запасами. Потім додайте один наскрізний тест.

Імпорти й константи:

```python
import logging
import os
from collections.abc import AsyncIterator, Iterator
```

```python
from knowledge_service.compatibility.models import DEFAULT_MODEL_ID
from knowledge_service.leases import lease_client
from knowledge_service.rate_limits import LIMITS, NAMESPACE
from knowledge_service.roles import Operation
```

```python
pytestmark = pytest.mark.integration

REDIS_URL_ENV = "KNOWLEDGE_SERVICE_TEST_REDIS_URL"
CONVERSATION = "0190a3a0-0000-7000-8000-000000000016"
```

Фікстури:

```python
@pytest.fixture
async def redis_url() -> str:
    """The test Redis, with no rate limit left over from an earlier run."""
    configured = os.environ.get(REDIS_URL_ENV)
    if not configured:
        pytest.skip(f"set {REDIS_URL_ENV} to a disposable Redis server")
    client = lease_client(configured)
    try:
        # redis-py leaves the keyword arguments of KEYS untyped.
        keys = await client.keys(f"{NAMESPACE}*")  # pyright: ignore[reportUnknownMemberType]
        if keys:
            await client.delete(*keys)
    finally:
        await client.aclose()
    return configured


@pytest.fixture
async def service(migrated_database: str, redis_url: str) -> AsyncIterator[FastAPI]:
    app = create_service(
        Settings(
            database_url=SecretStr(migrated_database),
            model_api_key=SecretStr("not-a-real-key"),
            oidc_issuer=ISSUER,
            redis_url=SecretStr(redis_url),
        )
    )
```

Тест, у кінці файлу:

```python
async def test_a_real_users_changes_are_limited_in_redis(
    keycloak: httpx.AsyncClient, service: FastAPI
) -> None:
    token = await token_of(keycloak, "alice")
    burst = LIMITS[Operation.MANAGE_OWN_CONVERSATIONS].burst

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=service), base_url="http://test"
    ) as client:
        statuses = [
            (
                await client.delete(
                    f"/v1/conversations/{CONVERSATION}",
                    headers={"Authorization": f"Bearer {token}"},
                )
            ).status_code
            for _ in range(burst + 1)
        ]

    assert statuses == [204] * burst + [429]
```

Він 31 раз видаляє Conversation, якої не існує. Видалення відповідає 204 незалежно від того, чи щось видалено (M07-T16), і ніщо тут не викликає платну модель. 31-ша відповідь — це 429 від справжнього Redis, прив'язана до справжньої особи alice з Keycloak.

**Перевірка:** `.venv/bin/python -m pytest -q tests/test_service.py` проходить. Коли працюють Keycloak, PostgreSQL і Redis, `make test-integration` містить `test_a_real_users_changes_are_limited_in_redis`, і він проходить.

## Крок 9 — Оновити документацію

**Без програмування на цьому кроці.** Чотири документи описують поведінку, яку змінив урок. Змінюйте лише показані речення.

**`docs/threat-model.md`.** Замініть рядок про потік Questions:

```markdown
| A Question floods the model to run up cost | Context and token budgets and one deadline per stream; each User may start 5 Questions at once and one more every 6 seconds, through `/v1/questions` and the chat completions adapter alike, counted in Redis under the verified User's ID (`rate_limits`); when Redis does not answer, the Question is refused with 503, never run unlimited | A daily token or cost budget per User; the limit counts requests, not tokens |
```

У рядку «A client with no identity reads or spends» змініть дві останні клітинки на:

```markdown
without an authenticator the endpoints answer 503; every route that changes something or spends money checks the caller's allowance for its operation after the role and before the body or ID, so a refused caller uses no allowance and a limited one causes no work | Limits on requests that fail authentication; they cost one token check each, and unknown key IDs refresh the keys at most once per 30 seconds |
```

У пункті Known gaps про `rate_message` замініть «with no limit until M09-T10.» на:

```text
at most 30 at once and one a second per User, the `manage_own_conversations` limit.
```

Замініть «- There are no rate limits until M09-T10.» на:

```markdown
- Rate limits count requests per User and operation, not model tokens or money, and reading routes (`GET`) have none. API processes decide with their own clocks, so a clock that is d seconds ahead lets about d divided by the interval more requests through, and a stored time more than a burst plus one minute ahead (`CLOCK_SKEW_MS`) is read as full, so a clock that jumps back further gives its User one fresh burst. An allowance is used when the request is admitted, so a request that then fails, such as a 404 or a model outage, still counts. A Redis outage refuses every limited route with 503 until it answers again; `/health/ready` checks only the database.
```

**`docs/architecture.md`.** В абзаці про `create_service` назвіть Redis серед обов'язкових налаштувань, а обмежувач — серед частин:

```markdown
`KNOWLEDGE_SERVICE_OIDC_ISSUER`, a model key, or `KNOWLEDGE_SERVICE_REDIS_URL`, sends every log line,
```

```markdown
database-backed stores, a `RedisRateLimiter` whose Redis calls give up
after half a second, and a readiness check that runs `SELECT 1` within
```

Додайте абзац просто перед тим, що починається з «`leases` holds short-lived, owned locks in Redis.»:

```markdown
`rate_limits` holds how often one User may run one operation. Every
Operation has a `RateLimit` in `LIMITS`: a burst allowed at once, then one
more request each interval. `RedisRateLimiter` keeps one key per User and
Operation, built only from the verified User ID, and decides in one Lua
step with the same arithmetic as `decide` (GCRA), so two API processes
never both take the last request. The key expires when the allowance is
full again. `create_app` checks it in `permit`, after the role and before
the ID or body, on every route that changes something or spends money,
and in the chat completions adapter; reading routes are not limited. A
refused request answers 429 `rate_limited` with `Retry-After`; a Redis
that does not answer refuses it with 503, never lets it through.
```

**`docs/operations.md`.** У розділі «Local Open WebUI» крок 3 стає таким:

```markdown
3. `make redis-up`, then `make api`: the API on `127.0.0.1:8000`. It
   keeps rate limits in Redis and refuses to start without it.
```

**`README.md`.** Узгодьте новий рядок довідки `make api` і додайте `make redis-up` до послідовності для Open WebUI:

```text
make api               Serve the API on 127.0.0.1:8000 against the demo database (needs redis-up)
```

```markdown
`make demo-db`, `make redis-up`, `make api`, then `make open-webui-up`, and finish the one-time
```

**Перевірка:** `make docs-check` проходить.

## Крок 10 — Запустити перевірки й навмисно зламати код

**Без програмування на цьому кроці**, крім тимчасових правок, які ви відкочуєте. Ви запускаєте всі перевірки, а потім ламаєте код у кількох вибраних місцях, щоб довести, що тести це помічають.

Запускайте в такому порядку:

```text
.venv/bin/python -m pytest -q tests/test_rate_limits.py tests/test_app_rate_limits.py
make redis-up
make format && make lint && make typecheck
make test-unit
make test-integration
make docs-check
git diff --check
```

У перевіреному прототипі пройшли 4056 модульних тестів і 991 інтеграційний тест, коли працювали PostgreSQL, Redis і Keycloak.

Потім зламайте кожен рядок нижче, запустіть три нові тестові файли, переконайтеся, що хоча б один тест падає, і відкотіть зміну. Запускайте з `PYTHONDONTWRITEBYTECODE=1`, щоб швидку правку ніколи не приховав застарілий `.pyc`.

| Зламати | Де | Має впасти |
|---|---|---|
| `if full_at_ms is None:` замість перевірки далекого майбутнього | `decide` | `test_a_stored_time_beyond_a_full_burst_is_read_as_full` |
| прибрати `start > now + burst * interval + skew or` | `_DECIDE` | `test_a_planted_far_future_value_never_locks_a_user_out` |
| прибрати `+ skew` з цього порівняння | `_DECIDE` | `test_redis_decides_exactly_as_the_python_steps` |
| повертати сиру відповідь замість `checked_reply(...)` | `RedisRateLimiter.check` | тести відповідей |
| ловити лише `(redis.RedisError, OSError)` | `RedisRateLimiter.check` | випадок з `ValueError` |
| `int(...)` замість `math.ceil(...)` | `rate_limited_refusal` | `test_retry_after_rounds_up_to_whole_seconds` |
| Questions `RateLimit(6, ...)` | `LIMITS` | `test_the_documented_limits_hold` |
| читати Question до `permit` | `admit` | `test_a_refused_body_is_never_read` |

У прототипі всі вісім поломок були спіймані.

Потім напишіть файл доказів `docs/evidence/M09-T10-apply-identity-aware-rate-limits.md` своїми словами. Додайте команди й кількості вище, навмисні поломки та свої відповіді на питання для роздумів.

**Перевірка:** кожна команда завершується з кодом 0, і кожна поломка змушує тест упасти.

## Контрольний список завершення

- [ ] `rate_limits.py` існує. Кожна `Operation` має ліміт, а Questions — це 5 одразу, далі одне кожні 6 секунд.
- [ ] Рішення в Redis — це один Lua-крок. Інтеграційні тести показують, що воно вирішує точно як `decide` і пропускає рівно одну пачку з 50 одночасних запитів.
- [ ] Ключ будується лише з Operation і перевіреного User ID. Заголовки, параметри query і другий токен нічого не змінюють.
- [ ] Кожен обслуговуваний маршрут не-`GET` і chat completions перевіряють запас після ролі й до ID чи тіла. Маршрути `GET` — ні.
- [ ] Відхилений запит отримує 429 `rate_limited` з `Retry-After`, округленим угору до цілих секунд, у нативному форматі або форматі OpenAI.
- [ ] Redis, який не працює, повільний або відповідає нісенітницею, дає 503 `dependency_unavailable` приблизно за пів секунди, і нічого не виконується.
- [ ] `create_service` відмовляється стартувати без `KNOWLEDGE_SERVICE_REDIS_URL` і завжди передає `RedisRateLimiter`. `make api` передає URL локального Redis.
- [ ] Модель загроз, architecture, operations і README кажуть, що змінилося.
- [ ] Форматування, lint, типи, модульні тести, інтеграційні тести, перевірка документації та `git diff --check` проходять.
- [ ] Кожна з восьми навмисних поломок змусила тест упасти.
- [ ] Файл доказів написано своїми словами.

Коли матимете код або помилку, поділіться ними, і я перегляну їх крок за кроком.

## Питання для роздумів

1. Припустімо, шосте Question alice відхилено з `Retry-After: 6`, і її скрипт чекає рівно 6 секунд. Чому після цього запит проходить, і що сталося б, якби сервер округлював 5,001 секунди вниз до 5, а не вгору до 6?
2. Запас витрачається, коли запит допущено, навіть якщо потім він не вдається через збій моделі. Що гірше для цього проєкту: User, який втрачає частину запасу через збої, чи скрипт, що надсилає зламані запити, які ніколи не рахуються? Поясніть чому.
3. Коли Redis не працює, кожен обмежений маршрут відповідає 503. Опишіть ситуацію, де пропускати запити при збої було б кращим вибором, і що мало б бути правдою щодо вартості чи зловживань.
4. Два процеси API працюють з годинниками, що розходяться на 300 мс. Спираючись на блок 6, приблизно скільки зайвих Questions міг би отримати User, і чому допуск `CLOCK_SKEW_MS` в одну хвилину не є лазівкою?
5. Які докази показали б, що цей дизайн хибний? Наприклад, що ви побачили б у логах чи в кількості 429, якби ліміт Questions «5 одразу, далі одне кожні 6 секунд» блокував звичайних користувачів Open WebUI, і що змінили б насамперед?
6. Якому одному тесту ви найбільше довіряли б, щоб він спіймав майбутній маршрут, який забув про ліміт, і чому?
