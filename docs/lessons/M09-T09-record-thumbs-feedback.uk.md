# M09-T09 — Записати оцінку «палець угору / вниз»

Англійська версія: [M09-T09-record-thumbs-feedback.md](M09-T09-record-thumbs-feedback.md)

Завдання: [M09-T09 — Record thumbs feedback](../curriculum/milestones/M09-product-interfaces/M09-T09-record-thumbs-feedback.md)

## Що ви зробите

Цей урок дає Користувачеві змогу через HTTP поставити «палець угору» чи «палець униз» своїй Відповіді (Answer), змінити оцінку і забрати її. Таблиця для оцінок існує з M02-T09, але поза тестами в неї ніхто не міг писати. Її єдиний записувач, `rate_message`, ніколи не перевіряв, кому належить Повідомлення (Message). Після уроку цю роботу безпечно роблять два маршрути, і кожна зміна лишає один рядок аудиту.

Конкретний приклад. alice поставила питання в Розмові (Conversation) `c1`. Сервіс зберіг її Питання (Question) як Повідомлення `q1`, а Відповідь на нього як Повідомлення `a1`:

```text
PUT /v1/conversations/c1/messages/a1/feedback   {"rating": "up"}
-> 200 {"message_id": "a1", "rating": "up", "rated_at": "2026-12-01T09:01:00Z"}
   one audit row: message.rated, allowed, {"rating": "up"}

PUT /v1/conversations/c1/messages/a1/feedback   {"rating": "up"}     (sent again)
-> 200, the same body; nothing written, no new audit row

PUT /v1/conversations/c1/messages/a1/feedback   {"rating": "down"}
-> 200 {"rating": "down", ...}; one more audit row with {"rating": "down"}

DELETE /v1/conversations/c1/messages/a1/feedback
-> 204; the rating is gone; one audit row: message.rating_removed, {"rating": "down"}

PUT /v1/conversations/c1/messages/a1/feedback   (sent by bob)
-> 404 answer_not_found, byte for byte what a made-up ID gets; one "denied" audit row
```

Цей урок містить код. Кроки 2–8 змінюють код або тести; кроки 1, 9 і 10 — це читання, документація і запуск перевірок.

| Що просить завдання | Де це зроблено |
|---|---|
| Одна позитивна або негативна оцінка на власну Відповідь | Блок 1; кроки 3 і 6 |
| Ідемпотентна зміна | Блок 2; крок 3 |
| Подія аудиту | Блоки 3 і 5; кроки 2 і 3 |
| Жодного автоматичного перенесення в навчання чи оцінювання | Блок 6; кроки 4 і 8 |
| HTTP-тести: власність, недійсна Відповідь, зміна, політика видалення, приватність сукупних даних | Крок 8 |
| Справжня інфраструктура там, де перевіряється її поведінка | Крок 8 (PostgreSQL для upsert, блокувань і каскаду) |
| Явна поведінка під час повтору й скасування | Блоки 2 і 4 |
| Пояснити, що спростувало б дизайн | Питання для роздумів |

Терміни, без яких урок не обійдеться:

- **Відповідь (Answer):** Повідомлення асистента з результатом `answered`, тобто таке, що цитує Chunks. Відповідь асистента, яка утрималася (abstained) або завершилася помилкою (failed), — це Повідомлення, але не Відповідь.
- **Власна Відповідь (owned Answer):** Відповідь у Розмові, власник якої — той, хто викликає. Розмова не видалена і не пройшла свій строк зберігання. Строк зберігання (retention deadline) — момент, коли Розмова спливає; типово через 30 днів після відкриття.
- **Ідемпотентний (idempotent):** той самий запит двічі дає той самий ефект, що й один раз, як двічі натиснута кнопка ліфта.
- **Upsert:** одна SQL-команда, яка вставляє рядок або оновлює його, якщо рядок з таким ключем уже є. У PostgreSQL це `INSERT ... ON CONFLICT ... DO UPDATE`.
- **Блокування рядка (row lock):** позначка, яку PostgreSQL ставить на рядок усередині транзакції. Інша транзакція, якій потрібне несумісне блокування того самого рядка, чекає, поки перша завершиться.

## Перед початком

Коду в цьому уроці небагато, але кожен рядок спирається на рішення. Кожен блок нижче показує ситуацію, що стається без рішення, факт про базу даних, на якому все тримається, і саме виправлення.

### 1. Оцінити можна лише власну Відповідь, а всі інші випадки виглядають однаково

**Ситуація.** У alice є Розмова `c1` з Питанням `q1` і Відповіддю `a1`. bob дізнається ID `a1`, скажімо, зі скриншота, яким поділилися, і надсилає оцінку.

**Що стається з нинішнім кодом.** Єдиний записувач — `rate_message`. Він бере ID Повідомлення та ID Користувача, і більше нічого:

```python
async def rate_message(
    connection: AsyncConnection, *, feedback: MessageFeedback
) -> MessageFeedback:
    """Store one rating per Message per User, replacing any earlier rating.

    Each rating also records a `message.rated` audit event in the same
    transaction: who rated which Message, up or down, and when.
    """
    if type(feedback) is not MessageFeedback:
        raise TypeError("feedback must be a MessageFeedback")
    statement = insert(message_feedback).values(_feedback_row(feedback))
    statement = statement.on_conflict_do_update(
        index_elements=["message_id", "user_id"],
        set_={
            "rating": statement.excluded.rating,
            "rated_at": statement.excluded.rated_at,
        },
    )
    await connection.execute(statement)
```

| Момент | bob | База даних |
|---|---|---|
| 1 | Оцінює `a1` як `down` | Зовнішній ключ лише перевіряє, що `a1` існує, тож рядок записано |
| 2 | Оцінює вигаданий ID | Зовнішній ключ відмовляє, і запит завершується помилкою |

**Прихований базовий факт.** Зовнішній ключ (foreign key) перевіряє, що рядок існує, але ніколи — кому він належить. Тож оцінка bob для Відповіді alice проходить, а два різні результати підказують bob, які ID справжні. Модель загроз уже записала це як відому прогалину.

**Наскільки це погано тут.** Сьогодні жоден маршрут не викликає `rate_message`, тож нічого не витікає. Обидва маршрути з цього уроку почали б витікати одразу, якби викликали його.

**Виправлення.** Нова перевірка, `_owned_answer`, шукає Повідомлення лише через власну живу Розмову того, хто викликає, з обома ID зі шляху, і лише якщо це Відповідь:

```python
async def _owned_answer(
    connection: AsyncConnection,
    owner_id: UserId,
    conversation_id: ConversationId,
    message_id: MessageId,
    now: datetime,
) -> bool:
    """Whether `message_id` is an Answer in the owner's live Conversation.

    A share lock on the Conversation's row holds a concurrent deletion back
    until this transaction ends; a deletion that committed first is seen,
    and the Answer reads as missing.
    """
    if type(message_id) is not MessageId or type(message_id.value) is not UUID:
        raise InvalidConversation("message_id must be a MessageId")
    found = await connection.scalar(
        sa.select(messages.c.message_id)
        .join(
            conversations,
            conversations.c.conversation_id == messages.c.conversation_id,
        )
        .where(
            _live(owner_id, conversation_id, now),
            messages.c.message_id == message_id.value,
            messages.c.role == MessageRole.ASSISTANT.value,
            messages.c.outcome == MessageOutcome.ANSWERED.value,
        )
        .with_for_update(read=True, of=conversations)
    )
    return found is not None
```

`_live`, фільтр, який уже існує, додає «цей ID Розмови, цей власник, не видалена, строк не минув». Кожна причина, з якої Повідомлення не можна оцінити, закінчується однаково: рядка немає, тож маршрут відповідає одним 404, `answer_not_found`.

| Випадок | Результат |
|---|---|
| Відповідь alice в живій Розмові alice | Можна оцінити |
| Запит bob на Відповідь alice | 404 |
| Власне Питання alice `q1` | 404 |
| Відповідь асистента, що утрималася або завершилася помилкою | 404 |
| `a1`, надіслана з ID іншої Розмови | 404 |
| Видалена Розмова або та, чий строк минув | 404 |
| Вигаданий ID | 404 |

Аналогія: гардероб віддає пальто лише за правильним номерком і правильній людині. Чи пальта немає, чи воно чуже, гардеробниця каже те саме: «для вас пальта немає».

### 2. Та сама оцінка вдруге нічого не пише

**Ситуація.** Браузер alice надсилає `{"rating": "up"}` двічі: alice клацнула двічі, або повтор спрацював після повільної мережі.

**Що стається зі звичайним upsert.** `rate_message` оновлює рядок щоразу, навіть коли нічого не змінилося:

| Момент | Запит 1 | Запит 2 | Рядок і журнал аудиту |
|---|---|---|---|
| 09:01:00 | Пише `up` | | `up` о 09:01:00; 1 подія |
| 09:01:02 | | Знову пише `up` | `up` о 09:01:02; 2 події |

Рядок змінив час, а журнал каже, що alice оцінила двічі. Хто згодом рахуватиме оцінки, порахує вдвічі.

**Прихований базовий факт.** `ON CONFLICT DO UPDATE` може мати `WHERE`. Коли наявний рядок не проходить цю умову, PostgreSQL його не чіпає, а `RETURNING` не повертає жодного рядка. Саме з цього порожнього результату код дізнається «нічого не змінилося», без другого запиту, який міг би змагатися з першим.

```sql
INSERT INTO message_feedback (message_id, user_id, rating, rated_at)
VALUES (:a1, :alice, 'up', :now)
ON CONFLICT (message_id, user_id) DO UPDATE
  SET rating = excluded.rating, rated_at = excluded.rated_at
  WHERE message_feedback.rating != excluded.rating
RETURNING message_feedback.rating;
```

| Збережено до | Надіслано | Рядок після | `RETURNING` | Подія аудиту |
|---|---|---|---|---|
| нічого | `up` | вставлено `up` | `up` | одна |
| `up` | `up` | без змін | жодного рядка | жодної |
| `up` | `down` | оновлено до `down` | `down` | одна |

**Що робить паралельність.** Коли два однакові запити приходять одночасно, другий чекає на блокування рядка, яке тримає перший. Після коміту першого другий бачить `up`, його `WHERE` хибний, і він нічого не пише. Тест надсилає обидва одночасно й перевіряє, що є рівно один рядок і одна подія.

**Було і стало.**

```python
    statement = insert(message_feedback).values(_feedback_row(feedback))
    statement = statement.on_conflict_do_update(
        index_elements=["message_id", "user_id"],
        set_={
            "rating": statement.excluded.rating,
            "rated_at": statement.excluded.rated_at,
        },
    )
    await connection.execute(statement)
```

```python
    feedback = MessageFeedback(
        message_id=message_id, user_id=owner_id, rating=rating, rated_at=now
    )
    statement = insert(message_feedback).values(_feedback_row(feedback))
    statement = statement.on_conflict_do_update(
        index_elements=["message_id", "user_id"],
        set_={
            "rating": statement.excluded.rating,
            "rated_at": statement.excluded.rated_at,
        },
        # The same rating again: no update, so RETURNING gives no row.
        where=message_feedback.c.rating != statement.excluded.rating,
    ).returning(message_feedback.c.rating)
    written = await connection.scalar(statement)
```

Аналогія: увімкнений вимикач лишається увімкненим, коли ви знову натискаєте «увімк.», і в журналі електрика не з'являється новий рядок.

### 3. Відмовлену спробу записано в аудит, тому сховище повертає None, а не кидає виняток

**Ситуація.** bob перебирає десять випадкових ID Повідомлень. Перевірка безпеки згодом хоче побачити, що хтось пробував.

**Що сталося б, якби сховище кидало виняток.** `DatabaseAnswerFeedback` відкриває транзакцію через `runtime.transaction()`. Коли виняток виходить з цього блоку, транзакція відкочується.

| Момент | Усередині транзакції | Після |
|---|---|---|
| 1 | Перевірка не знаходить власної Відповіді | |
| 2 | Вставлено рядок аудиту `denied` | |
| 3 | Кинуто виняток | Відкат: рядка `denied` немає |

**Прихований базовий факт.** Відкат (rollback) прибирає кожен запис у транзакції, разом із рядком аудиту. Тому результат «не знайдено» має бути значенням, що повертається: `None` з `rate_answer` і `False` з `remove_rating`. Маршрут перетворює його на 404 після коміту. `delete_conversation` уже працює так і повертає `False`.

**Наскільки це погано тут.** Без цього жодна спроба перебору не лишила б сліду. Ціна виправлення — кожна відмовлена спроба пише один рядок. Обмеження частоти запитів з'являться в M09-T10.

### 4. Оцінка чекає на видалення, що вже триває

**Ситуація.** alice видаляє Розмову `c1` в одній вкладці, поки в іншій вкладці alice оцінює `a1`.

**Що стається без блокування.**

| Момент | Видалення | Оцінка | Що бачать інші |
|---|---|---|---|
| 1 | Ставить `deleted_at` на `c1`, без коміту | | `c1` жива |
| 2 | | Читає `c1`: ще жива | `c1` жива |
| 3 | Комітить | | `c1` видалена |
| 4 | | Пише оцінку й подію `allowed`, комітить | Оцінка на видаленій Розмові |

Очищення (purge) згодом прибере оцінку разом із Повідомленням, тож шкода невелика. Але журнал аудиту каже «allowed» про те, що сталося вже після видалення.

**Прихований базовий факт.** `SELECT ... FOR SHARE` бере спільне блокування на рядки, які читає. `UPDATE` того самого рядка потребує сильнішого блокування, тож хтось із них чекає на іншого. За READ COMMITTED, рівня ізоляції проєкту, блокувальне читання, яке довелося чекати, після коміту іншої транзакції читає рядок знову і застосовує свій `WHERE` до нової версії.

```sql
SELECT messages.message_id
FROM messages JOIN conversations ON conversations.conversation_id = messages.conversation_id
WHERE conversations.conversation_id = :c1 AND conversations.owner_id = :alice
  AND conversations.deleted_at IS NULL AND conversations.retention_deadline > :now
  AND messages.message_id = :a1 AND messages.role = 'assistant'
  AND messages.outcome = 'answered'
FOR SHARE OF conversations;
```

У SQLAlchemy це `.with_for_update(read=True, of=conversations)`: `read=True` робить з нього `FOR SHARE`, а `of=` блокує лише рядок Розмови.

| Момент | Видалення | Оцінка з `FOR SHARE` |
|---|---|---|
| 1 | Тримає блокування рядка `c1`, без коміту | |
| 2 | | Чекає на блокування |
| 3 | Комітить | Читає `c1` знову: `deleted_at` стоїть, рядка немає; повертає `None`, тобто 404 |

Якщо оцінка бере блокування першою, тоді видалення чекає, поки оцінка закомітиться. Обидва порядки дають правдивий журнал. Тест тримає видалення відкритим, перевіряє, що оцінка ще чекає, тоді комітить і перевіряє `None`.

Аналогія: бібліотекар не ставить повернену книжку на полицю, яку колега саме зараз знімає; він чекає, дивиться ще раз і бачить, що полиці вже немає.

### 5. Нова дія аудиту потребує міграції

Прибрати оцінку — це інша дія, ніж поставити її, тож вона має власну назву, `message.rating_removed`. База даних звіряє кожну назву дії з фіксованим списком, обмеженням перевірки (check constraint) `ck_audit_events_action`. Нова назва лише в Python зробила б вставку невдалою. Тому урок змінює три місця разом: перелік `AuditAction`, обмеження в `persistence/schema.py` і нову міграцію Alembic, яка замінює обмеження. Її відкат відмовляється працювати, щойно записане бодай одне прибирання, бо журнал аудиту ніколи не переписують заради відкату, як і в M09-T02.

### 6. Приватно, і лише сигнал

Відповідь на оцінку містить власну оцінку того, хто викликає, і нічого більше: ні лічильника, ні чужих оцінок, ні ID користувача. Жоден маршрут не читає оцінки назад, тож немає сукупних даних, які могли б витекти. Метадані аудиту містять лише слово `up` або `down`. Глосарій у `CONTEXT.md` називає оцінку Сигналом відгуку (Feedback Signal), який «потребує перегляду перед будь-яким використанням в оцінюванні чи навчанні». Тож ніщо в цьому уроці не копіює оцінку в прогін оцінювання, Evaluation Dataset чи Job, а тест перевіряє, що ці таблиці лишаються незмінними.

### Відомі обмеження

- **Жоден клієнт ще не має ID Повідомлення.** `/v1/questions` передає Відповідь потоком, але не зберігає хід розмови, тож жоден клієнт не дізнається `a1`. Сьогодні маршрути працюють на ходах, збережених через `add_turn`, як у тестах. «Пальці» Open WebUI лишаються всередині Open WebUI.
- **Оцінка може чекати.** Вона чекає стільки, скільки інша транзакція тримає блокування рядка її Розмови. Проєкт не задає тайм-ауту блокування.
- **Відмовлені спроби не обмежені.** Кожна пише рядок `denied`; M09-T10 додає обмеження частоти.
- **Повторені ключі JSON.** `{"rating": "up", "rating": "down"}` зберігає `down`, останнє значення, як і кожне інше тіло запиту в API.

## Крок 1 — Прочитати й передбачити

**Без коду в цьому кроці.**

Цей крок потрібен, щоб ви побачили прогалину, перш ніж її закрити. Відкрийте `src/knowledge_service/persistence/conversations.py` і прочитайте `rate_message`, потім `delete_conversation`. Відкрийте `src/knowledge_service/api_routes.py` і знайдіть два рядки про відгук з позначкою `_PLANNED` і завданням `M09-T09`.

Передбачте, а тоді звірте з блоками 1 і 3:

- Що робить `rate_message`, коли bob надсилає ID Повідомлення alice?
- Чому `delete_conversation` повертає `False`, а не кидає виняток, коли нічого не видалено?

**Перевірка:** ви можете пояснити кожну відповідь одним реченням.

## Крок 2 — Додати дію аудиту та її міграцію

**Крок з кодом.**

**Простими словами.** Журнал аудиту приймає назви дій лише з фіксованого списку, і в Python, і в базі даних. Цей крок додає в обидва списки одну назву для «оцінку прибрано». Після нього база даних прийме рядок, який пише крок 3.

| Файл | Зміна |
|---|---|
| `src/knowledge_service/audit.py` | Один елемент переліку |
| `src/knowledge_service/persistence/schema.py` | Одна назва в обмеженні перевірки |
| `migrations/versions/c5d6e7f8a9b0_rating_removal.py` | Новий файл: замінює обмеження |

У `src/knowledge_service/audit.py`, наприкінці `AuditAction`:

```python
    SOURCE_DISABLED = "source.disabled"
    MESSAGE_RATING_REMOVED = "message.rating_removed"
```

У `src/knowledge_service/persistence/schema.py` завершіть список у `ck_audit_events_action` так:

```python
        " 'source.updated', 'source.enabled', 'source.disabled',"
        " 'message.rating_removed')",
        name="ck_audit_events_action",
```

Створіть `migrations/versions/c5d6e7f8a9b0_rating_removal.py`. Він повторює `a3b4c5d6e7f8_source_administration.py` і йде після нинішньої голови, `b4c5d6e7f8a9`:

```python
"""rating removal

Revision ID: c5d6e7f8a9b0
Revises: b4c5d6e7f8a9
Create Date: 2026-12-01 09:00:00.000000

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c5d6e7f8a9b0"
down_revision: str | Sequence[str] | None = "b4c5d6e7f8a9"

OLD_ACTIONS = (
    "'source.registered', 'document.availability_changed',"
    " 'conversation.deleted', 'job.queued', 'job.failed',"
    " 'evaluation_run.started', 'question.asked', 'document.read',"
    " 'document.access_changed', 'synchronization.finished',"
    " 'message.rated', 'embedding_migration.started',"
    " 'embedding_migration.switched', 'job.retried', 'job.cancelled',"
    " 'source.updated', 'source.enabled', 'source.disabled'"
)
NEW_ACTIONS = OLD_ACTIONS + ", 'message.rating_removed'"


def _audit_actions(actions: str) -> None:
    op.drop_constraint("ck_audit_events_action", "audit_events", type_="check")
    op.create_check_constraint(
        "ck_audit_events_action", "audit_events", f"action in ({actions})"
    )


def upgrade() -> None:
    _audit_actions(NEW_ACTIONS)


def downgrade() -> None:
    # The audit log is append-only: a recorded removal is never deleted to
    # make a downgrade fit, so the downgrade stops instead.
    op.execute(
        "do $$ begin"
        " if exists (select 1 from audit_events"
        " where action = 'message.rating_removed') then"
        " raise exception 'rating removals are recorded; cannot downgrade';"
        " end if; end $$"
    )
    _audit_actions(OLD_ACTIONS)
```

**Перевірка:** `.venv/bin/alembic heads` друкує `c5d6e7f8a9b0 (head)`. Тести міграцій запускаються в кроці 10.

## Крок 3 — Ставити й прибирати оцінку власної Відповіді в базі даних

**Крок з кодом.**

**Простими словами.** Ці дві функції — серце уроку. Одна ставить оцінку власника його Відповіді і пише лише тоді, коли оцінка змінюється; друга прибирає її. Обидві спершу перевіряють, що Повідомлення — власна Відповідь того, хто викликає, і записують один рядок аудиту на зміну або на відмовлену спробу. Після цього кроку правила з блоків 1–4 діють для будь-якого виклику, через HTTP чи ні.

| Функція | Робить |
|---|---|
| `rate_answer` | Повертає збережену оцінку або `None`, якщо це не власна Відповідь |
| `remove_rating` | Повертає `True` або `False`, якщо це не власна Відповідь |
| `_owned_answer` | Перевірка з блоку 1 з блокуванням з блоку 4 |
| `_record_rating_event` | Один рядок аудиту: `allowed` з оцінкою або `denied` без неї |
| `_request` | Відкидає ID запиту, який не є `UUID` |

Усе це йде в `src/knowledge_service/persistence/conversations.py`. Файл уже імпортує все потрібне.

Спершу додайте нову обіцянку в docstring модуля, після пункту «Feedback is audited»:

```python
- **One rating per owned Answer.** `rate_answer` and `remove_rating` act
  only on an Answer in the owner's live Conversation; anything else, a
  Question, an abstained reply, or another User's Answer, reads as missing.
  The same rating twice writes nothing and records nothing; a change or a
  removal records one event. A refused attempt records one `denied` event.
```

і назвіть дві нові функції в першому реченні:

```python
The answering flow uses only the owner-scoped functions: `start_conversation`,
`add_message`, `add_turn`, `read_conversation`, `delete_conversation`,
`rate_answer`, and `remove_rating`.
```

Потім додайте функції після `delete_conversation` і перед `_live`:

```python
async def rate_answer(
    connection: AsyncConnection,
    *,
    owner_id: UserId,
    conversation_id: ConversationId,
    message_id: MessageId,
    rating: MessageRating,
    now: datetime,
    request_id: UUID | None = None,
) -> MessageFeedback | None:
    """Set the owner's rating of one of their Answers; None if it is not one.

    The same rating again changes nothing: no write, no new time, no event.
    A new or changed rating records one `message.rated` event with it.
    None means no live Answer of this owner has this ID; that attempt
    records a `denied` event, the same for every reason.
    """
    if type(rating) is not MessageRating:
        raise InvalidConversation("rating must be a MessageRating")
    now = _utc(now)
    _request(request_id)
    if not await _owned_answer(connection, owner_id, conversation_id, message_id, now):
        await _record_rating_event(
            connection,
            AuditAction.MESSAGE_RATED,
            owner_id,
            message_id,
            now,
            request_id,
            rating=None,
        )
        return None
    feedback = MessageFeedback(
        message_id=message_id, user_id=owner_id, rating=rating, rated_at=now
    )
    statement = insert(message_feedback).values(_feedback_row(feedback))
    statement = statement.on_conflict_do_update(
        index_elements=["message_id", "user_id"],
        set_={
            "rating": statement.excluded.rating,
            "rated_at": statement.excluded.rated_at,
        },
        # The same rating again: no update, so RETURNING gives no row.
        where=message_feedback.c.rating != statement.excluded.rating,
    ).returning(message_feedback.c.rating)
    written = await connection.scalar(statement)
    if written is None:
        # The upsert locked the row, so it is still there to read.
        record = (
            (
                await connection.execute(
                    sa.select(message_feedback).where(
                        message_feedback.c.message_id == message_id.value,
                        message_feedback.c.user_id == owner_id.value,
                    )
                )
            )
            .mappings()
            .one()
        )
        return _feedback_from(dict(record))
    await _record_rating_event(
        connection,
        AuditAction.MESSAGE_RATED,
        owner_id,
        message_id,
        now,
        request_id,
        rating=rating,
    )
    return feedback


async def remove_rating(
    connection: AsyncConnection,
    *,
    owner_id: UserId,
    conversation_id: ConversationId,
    message_id: MessageId,
    now: datetime,
    request_id: UUID | None = None,
) -> bool:
    """Remove the owner's rating of one of their Answers, if it has one.

    Returns False when no live Answer of this owner has this ID, and records
    a `denied` event. Removing a rating records one `message.rating_removed`
    event with the rating it removed; an Answer with no rating records none.
    """
    now = _utc(now)
    _request(request_id)
    if not await _owned_answer(connection, owner_id, conversation_id, message_id, now):
        await _record_rating_event(
            connection,
            AuditAction.MESSAGE_RATING_REMOVED,
            owner_id,
            message_id,
            now,
            request_id,
            rating=None,
        )
        return False
    removed = await connection.scalar(
        sa.delete(message_feedback)
        .where(
            message_feedback.c.message_id == message_id.value,
            message_feedback.c.user_id == owner_id.value,
        )
        .returning(message_feedback.c.rating)
    )
    if removed is not None:
        await _record_rating_event(
            connection,
            AuditAction.MESSAGE_RATING_REMOVED,
            owner_id,
            message_id,
            now,
            request_id,
            rating=MessageRating(removed),
        )
    return True


async def _owned_answer(
    connection: AsyncConnection,
    owner_id: UserId,
    conversation_id: ConversationId,
    message_id: MessageId,
    now: datetime,
) -> bool:
    """Whether `message_id` is an Answer in the owner's live Conversation.

    A share lock on the Conversation's row holds a concurrent deletion back
    until this transaction ends; a deletion that committed first is seen,
    and the Answer reads as missing.
    """
    if type(message_id) is not MessageId or type(message_id.value) is not UUID:
        raise InvalidConversation("message_id must be a MessageId")
    found = await connection.scalar(
        sa.select(messages.c.message_id)
        .join(
            conversations,
            conversations.c.conversation_id == messages.c.conversation_id,
        )
        .where(
            _live(owner_id, conversation_id, now),
            messages.c.message_id == message_id.value,
            messages.c.role == MessageRole.ASSISTANT.value,
            messages.c.outcome == MessageOutcome.ANSWERED.value,
        )
        .with_for_update(read=True, of=conversations)
    )
    return found is not None


async def _record_rating_event(
    connection: AsyncConnection,
    action: AuditAction,
    owner_id: UserId,
    message_id: MessageId,
    now: datetime,
    request_id: UUID | None,
    *,
    rating: MessageRating | None,
) -> None:
    """One event: `allowed` with the rating, or `denied` without one."""
    await record_audit_event(
        connection,
        AuditEvent(
            event_id=AuditEventId.new(),
            occurred_at=now,
            actor_id=owner_id,
            action=action,
            target_kind=AuditTargetKind.MESSAGE,
            target_id=message_id.value,
            decision=AuditDecision.DENIED if rating is None else AuditDecision.ALLOWED,
            outcome=AuditOutcome.FAILED if rating is None else AuditOutcome.SUCCEEDED,
            request_id=request_id,
            run_id=None,
            metadata={} if rating is None else {"rating": rating.value},
        ),
    )


def _request(request_id: object) -> None:
    if request_id is not None and type(request_id) is not UUID:
        raise TypeError("request_id must be a UUID")
```

Три деталі, на які варто глянути в коді:

- У гілці «нічого не змінилося» збережений рядок читається назад і повертається. Його `rated_at` — старий час, тож повторений запит отримує точно першу відповідь. Upsert заблокував цей рядок, тож прибирання не може видалити його посередині.
- `_owned_answer` перевіряє тип `message_id` до будь-якого SQL, як `_owner` і `_id` уже роблять для двох інших ID.
- `remove_rating` записує оцінку, яку прибрав, прочитану через `RETURNING`, тож журнал каже, що саме забрали.

**Перевірка:** `.venv/bin/ruff check src` і `.venv/bin/pyright` проходять.

## Крок 4 — Дати застосунку сховище відгуків

**Крок з кодом.**

**Простими словами.** Маршрути не мають самі відкривати транзакції. Це робить цей невеликий клас: кожен виклик відкриває одну транзакцію, викликає функцію з кроку 3 з поточним часом і комітить оцінку разом із рядком аудиту. Це окремий клас, а не сховище Розмов, тож наявні тестові підробки для видалення лишаються чинними.

Створіть `src/knowledge_service/answering/feedback_store.py`:

```python
"""The caller's ratings of their own Answers, as an HTTP request reaches them.

`DatabaseAnswerFeedback` is the `AnswerFeedback` an entry point gives the
app. Each call runs in one transaction of its own, with the owner from the
caller's verified token, so the rating and its audit event commit together.
A rating is a signal for a person to review: nothing here copies it into an
Evaluation Dataset, a Job, or training data.
"""

from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID

from knowledge_service.conversations import MessageFeedback, MessageRating
from knowledge_service.database import DatabaseRuntime
from knowledge_service.identifiers import ConversationId, MessageId, UserId
from knowledge_service.persistence.conversations import rate_answer, remove_rating


def _utc_now() -> datetime:
    return datetime.now(UTC)


class DatabaseAnswerFeedback:
    """The caller's ratings of their own Answers in PostgreSQL."""

    def __init__(
        self, runtime: DatabaseRuntime, clock: Callable[[], datetime] = _utc_now
    ) -> None:
        self._runtime = runtime
        self._clock = clock

    async def rate(
        self,
        *,
        owner_id: UserId,
        conversation_id: ConversationId,
        message_id: MessageId,
        rating: MessageRating,
        request_id: UUID,
    ) -> MessageFeedback | None:
        """The owner's rating after this call, or None if it is not their Answer."""
        async with self._runtime.transaction() as connection:
            return await rate_answer(
                connection,
                owner_id=owner_id,
                conversation_id=conversation_id,
                message_id=message_id,
                rating=rating,
                now=self._clock(),
                request_id=request_id,
            )

    async def remove(
        self,
        *,
        owner_id: UserId,
        conversation_id: ConversationId,
        message_id: MessageId,
        request_id: UUID,
    ) -> bool:
        """Remove the owner's rating; False if it is not their Answer."""
        async with self._runtime.transaction() as connection:
            return await remove_rating(
                connection,
                owner_id=owner_id,
                conversation_id=conversation_id,
                message_id=message_id,
                now=self._clock(),
                request_id=request_id,
            )
```

Аргумент `clock` дає тестам рухати час уручну, як у `DatabaseConversationStore`.

**Перевірка:** `.venv/bin/pyright` проходить.

## Крок 5 — Додати форми запиту й відповіді

**Крок з кодом.**

**Простими словами.** Ці дві моделі — те, що HTTP-клієнт надсилає і отримує. Запит приймає рівно одне поле з одним із двох слів і відкидає все інше. Відповідь містить власну оцінку того, хто викликає, і нічого, що могло б описати інших Користувачів.

У `src/knowledge_service/contracts.py` додайте `Literal` до імпорту з `typing`:

```python
from typing import Annotated, Literal
```

і додайте в кінець файлу:

```python
class RatingRequest(BaseModel):
    """The caller's rating of one of their Answers: thumbs up or down."""

    model_config = _STRICT_BODY

    rating: Literal["up", "down"]


class AnswerRating(BaseModel):
    """The caller's own current rating of one Answer, and nobody else's."""

    message_id: UUID
    rating: Literal["up", "down"]
    rated_at: datetime
```

`_STRICT_BODY` уже існує: `extra="forbid"` відкидає `{"rating": "up", "weight": 5}`, а `strict=True` відкидає `true` там, де має бути рядок.

**Перевірка:** `.venv/bin/ruff check src` проходить.

## Крок 6 — Обслуговувати два маршрути

**Крок з кодом.**

**Простими словами.** Ці маршрути перетворюють HTTP-запит на один виклик сховища відгуків. Вони перевіряють у такому порядку: хто викликає, чи дозволяє його роль керувати власними Розмовами, чи обидва ID записані як UUID, і лише тоді читають тіло. Результат «не ваше» щоразу стає тим самим 404.

| Порядок | Перевірка | Відмова |
|---|---|---|
| 1 | Токен | 401 |
| 2 | Роль `manage_own_conversations` | 403 |
| 3 | Обидва ID у канонічному написанні UUID | 422 |
| 4 | Тіло (лише PUT), не більше 64 KiB | 413 або 422 |
| 5 | Сховище підключене | 503 `feedback_unavailable` |
| 6 | Власна Відповідь | 404 `answer_not_found` |

Усі зміни — у `src/knowledge_service/app.py`. Додайте до імпортів:

```python
from knowledge_service.contracts import (
    AnswerRating,
```

```python
    Question,
    RatingRequest,
```

```python
from knowledge_service.conversations import MessageFeedback, MessageRating
```

```python
from knowledge_service.identifiers import (
    ConversationId,
    JobId,
    MessageId,
    SourceId,
    UserId,
)
```

Додайте порт після `ConversationStore`:

```python
class AnswerFeedback(Protocol):
    """The caller's ratings of their own Answers.

    `DatabaseAnswerFeedback` is the implementation. `rate` returns the
    owner's rating after the call, and `remove` returns True; each returns
    None or False when no live Answer of the owner's has this ID, whatever
    the reason, so the response cannot tell the reasons apart.
    """

    async def rate(
        self,
        *,
        owner_id: UserId,
        conversation_id: ConversationId,
        message_id: MessageId,
        rating: MessageRating,
        request_id: UUID,
    ) -> MessageFeedback | None: ...

    async def remove(
        self,
        *,
        owner_id: UserId,
        conversation_id: ConversationId,
        message_id: MessageId,
        request_id: UUID,
    ) -> bool: ...
```

Додайте параметр до `create_app` після `conversations`:

```python
    conversations: ConversationStore | None = None,
    feedback: AnswerFeedback | None = None,
```

Додайте два маршрути одразу після `delete_own_conversation`:

```python
    @app.put(
        "/v1/conversations/{conversation_id}/messages/{message_id}/feedback",
        response_model=AnswerRating,
        responses=error_responses(404, 413),
        openapi_extra=body_schema(RatingRequest),
    )
    async def rate_own_answer(
        request: Request, conversation_id: Identifier, message_id: Identifier
    ) -> AnswerRating | JSONResponse:
        # Who, then whether they may, then which Answer, then the rating.
        caller = await authenticate(request)
        require(caller.roles, Operation.MANAGE_OWN_CONVERSATIONS)
        request_id = request_id_from(request)
        if not (
            CANONICAL_ID.fullmatch(conversation_id)
            and CANONICAL_ID.fullmatch(message_id)
        ):
            return failure_response(kind=FailureKind.VALIDATION, request_id=request_id)
        rating = cast(RatingRequest, await read_body(request, RatingRequest))
        if feedback is None:
            return _feedback_unavailable(request_id)
        try:
            # The owner is the caller; nothing in the request can name another.
            stored = await feedback.rate(
                owner_id=caller.reader.user_id,
                conversation_id=ConversationId.parse(conversation_id),
                message_id=MessageId.parse(message_id),
                rating=MessageRating(rating.rating),
                request_id=request_id,
            )
        except asyncio.CancelledError:
            raise
        except Exception as error:
            logger.error("answer rating failed: %s", type(error).__name__)
            return failure_response(kind=classify_failure(error), request_id=request_id)
        if stored is None:
            return _answer_not_found(request_id)
        # Only the caller's own rating: never a count or another User's.
        return AnswerRating(
            message_id=stored.message_id.value,
            rating=stored.rating.value,
            rated_at=stored.rated_at,
        )

    @app.delete(
        "/v1/conversations/{conversation_id}/messages/{message_id}/feedback",
        status_code=204,
        responses=error_responses(404),
    )
    async def remove_own_rating(
        request: Request, conversation_id: Identifier, message_id: Identifier
    ) -> Response:
        caller = await authenticate(request)
        require(caller.roles, Operation.MANAGE_OWN_CONVERSATIONS)
        request_id = request_id_from(request)
        if not (
            CANONICAL_ID.fullmatch(conversation_id)
            and CANONICAL_ID.fullmatch(message_id)
        ):
            return failure_response(kind=FailureKind.VALIDATION, request_id=request_id)
        if feedback is None:
            return _feedback_unavailable(request_id)
        try:
            found = await feedback.remove(
                owner_id=caller.reader.user_id,
                conversation_id=ConversationId.parse(conversation_id),
                message_id=MessageId.parse(message_id),
                request_id=request_id,
            )
        except asyncio.CancelledError:
            raise
        except Exception as error:
            logger.error("rating removal failed: %s", type(error).__name__)
            return failure_response(kind=classify_failure(error), request_id=request_id)
        if not found:
            return _answer_not_found(request_id)
        # The same whether a rating was removed or there was none.
        return Response(status_code=204)
```

Додайте дві відмови поруч із `_jobs_unavailable`, на рівні модуля:

```python
def _feedback_unavailable(request_id: UUID) -> JSONResponse:
    return error_response(
        status_code=503,
        code="feedback_unavailable",
        message="Feedback is unavailable",
        request_id=request_id,
    )


def _answer_not_found(request_id: UUID) -> JSONResponse:
    # One answer for missing, another User's, deleted, and not an Answer.
    return error_response(
        status_code=404,
        code="answer_not_found",
        message="No such Answer",
        request_id=request_id,
    )
```

Потім позначте обидва рядки про відгук у `src/knowledge_service/api_routes.py` як обслуговувані: змініть `_PLANNED` на `_SERVED` у двох рядках із завданням `"M09-T09"`.

Нарешті підключіть справжнє сховище в `src/knowledge_service/service.py`:

```python
from knowledge_service.answering.feedback_store import DatabaseAnswerFeedback
```

```python
        conversations=DatabaseConversationStore(runtime),
        feedback=DatabaseAnswerFeedback(runtime),
```

**Перевірка:** `.venv/bin/pyright` проходить. Запуск `.venv/bin/python -m pytest -q tests/test_api_routes.py` падає на задокументованих статусах помилок; це виправить крок 7.

## Крок 7 — Оновити наявні тести маршрутів

**Крок з кодом.**

**Простими словами.** Два тестові файли перевіряють кожен обслуговуваний маршрут. Один перевіряє статуси помилок, які документує кожен маршрут. Інший перевіряє, що кожен маршрут пускає саме потрібні ролі й не читає тіло до перевірки ролі. Обидва мають знати про нові маршрути й про підробне сховище відгуків.

У `tests/test_api_routes.py` додайте до `ROUTE_ERRORS`:

```python
    (
        "PUT",
        "/v1/conversations/{conversation_id}/messages/{message_id}/feedback",
    ): {404, 413},
    (
        "DELETE",
        "/v1/conversations/{conversation_id}/messages/{message_id}/feedback",
    ): {404},
```

У `tests/test_app_authentication.py` — п'ять змін. Читайте також тіла `PUT` у тесті «до ролі»:

```python
WITH_BODY = [route for route, _ in PROTECTED if route[0] in ("POST", "PATCH", "PUT")]
```

Дайте маршруту PUT коректне тіло в `BODIES`:

```python
    (
        "PUT",
        "/v1/conversations/{conversation_id}/messages/{message_id}/feedback",
    ): {"rating": "up"},
```

Додайте підробне сховище перед `class Reading`:

```python
class Rating:
    """A feedback store that records each request, and finds no Answer."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    async def rate(self, **request: Any) -> None:
        self.calls.append(request)

    async def remove(self, **request: Any) -> bool:
        self.calls.append(request)
        return False
```

Підключіть його в `full_app`: новий останній параметр `feedback: Rating | None = None` і:

```python
        feedback=feedback or Rating(),
```

а в `test_each_protected_route_admits_exactly_the_roles_that_permit_it` створіть `Rating()`, передайте його, заповніть `{message_id}` і врахуйте його виклики:

```python
    synchronizations, feedback = Synchronizing(), Rating()
    token = verified(realm_access={"roles": sorted(roles)})
    app = full_app(
        source,
        {"token": token},
        conversations,
        jobs,
        decisions,
        sources,
        synchronizations,
        feedback,
    )
    method, path = route
    for name in ("{conversation_id}", "{message_id}", "{job_id}", "{source_id}"):
```

```python
        or synchronizations.calls
        or feedback.calls
    )
    assert bool(reached) is allowed
```

**Перевірка:** `.venv/bin/python -m pytest -q tests/test_api_routes.py tests/test_app_authentication.py` проходить.

## Крок 8 — Написати HTTP-тести проти PostgreSQL

**Крок з кодом.**

**Простими словами.** Цей файл надсилає справжні HTTP-запити до застосунку, який працює зі справжньою базою PostgreSQL. Він покриває кожен випадок, який називає завдання: власність, Повідомлення, що не є Відповіддю, зміну, прибирання, видалену Розмову, приватність і те, що нічого не переноситься далі. Два тести запускають запити одночасно, бо upsert і блокування показують свою цінність лише під паралельним навантаженням.

| Група тестів | Що доводить |
|---|---|
| Успіх і зміна | Відповідь, рядок і рядок аудиту; та сама оцінка двічі нічого не змінює; зміна — ще одна подія |
| Прибирання | Прибрано один раз, записано в аудит один раз, друге прибирання — тихий 204 |
| Власність і недійсні Відповіді | bob отримує однакові до байта 404; Питання, відповіді, що утрималися або завершилися помилкою, і невідповідні ID — 404; неправильний ввід — 422 без SQL; без ролі — 403 |
| Політика видалення | Видалена Розмова чи та, чий строк минув, — 404; оцінки зникають каскадом, коли рядки Розмови очищають |
| Приватність і жодного перенесення | Немає маршруту GET; немає тексту Повідомлень у рядках аудиту; не з'являється ні прогону оцінювання, ні Job |
| Паралельність | Два однакові PUT одночасно зберігаються й записуються в аудит один раз; оцінка чекає на відкрите видалення, а тоді нічого не знаходить |

Створіть `tests/test_answer_feedback_integration.py`:

```python
"""Thumbs feedback on an Answer, over HTTP and real PostgreSQL.

`PUT` and `DELETE /v1/conversations/{conversation_id}/messages/{message_id}/
feedback` run as the token's User, with the real `DatabaseAnswerFeedback`:

- **Ownership.** Only an Answer in the caller's live Conversation can be
  rated; another User's, a Question, an abstained reply, and a missing ID
  all answer the same 404, and each refused attempt is audited.
- **Idempotent.** The same rating twice writes and records nothing new; a
  change or a removal records one event, in the same transaction.
- **Deletion.** A deleted Conversation's Answers cannot be rated, and its
  ratings go with its rows.
- **Private, and only a signal.** A response holds the caller's own rating
  and nothing else; no rating becomes an evaluation run or a Job.
"""

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
import sqlalchemy as sa
from pydantic import SecretStr

from authorization_scenarios import Person
from knowledge_service.answering.feedback_store import DatabaseAnswerFeedback
from knowledge_service.app import create_app
from knowledge_service.conversations import (
    ConversationLimits,
    MessageOutcome,
    MessageRating,
    MessageReference,
)
from knowledge_service.database import DatabaseRuntime, create_database_runtime
from knowledge_service.documents import ContentVersion
from knowledge_service.identifiers import (
    ChunkId,
    ConversationId,
    DocumentId,
    MessageId,
)
from knowledge_service.identity.context import (
    AuthenticationError,
    Caller,
    Unauthenticated,
)
from knowledge_service.persistence.conversations import (
    add_turn,
    delete_conversation,
    rate_answer,
    start_conversation,
)
from knowledge_service.persistence.schema import (
    audit_events,
    conversations,
    evaluation_runs,
    jobs,
    message_feedback,
)
from knowledge_service.roles import ApplicationRole
from knowledge_service.settings import Settings

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
LIMITS = ConversationLimits(retention=timedelta(days=30), max_messages=10)
REQUEST_ID = UUID("0190a3a0-0000-7000-8000-0000000000cc")
MARKER = "FEEDBACK-MARKER-5521"
ALICE = Person("alice", ("/engineering",))
BOB = Person("bob", ("/engineering",))
MANAGER = Person("morgan", ("/engineering",))
CALLERS = {
    "Bearer alice": Caller(
        reader=ALICE.context(), roles=frozenset({ApplicationRole.USER})
    ),
    "Bearer bob": Caller(reader=BOB.context(), roles=frozenset({ApplicationRole.USER})),
    "Bearer morgan": Caller(
        reader=MANAGER.context(), roles=frozenset({ApplicationRole.CONTENT_MANAGER})
    ),
}
CITED = (
    MessageReference(
        chunk_id=ChunkId.new(),
        document_id=DocumentId.new(),
        content_version=ContentVersion(1),
    ),
)


class Tokens:
    """Gives each test token the caller its claims would give."""

    async def authenticate(self, headers: list[str]) -> Caller:
        if len(headers) == 1 and headers[0] in CALLERS:
            return CALLERS[headers[0]]
        raise Unauthenticated("test", error=AuthenticationError.INVALID_TOKEN)


class Clock:
    """A clock the test moves by hand."""

    def __init__(self) -> None:
        self.now = NOW + timedelta(minutes=1)

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
async def runtime(migrated_database: str) -> AsyncIterator[DatabaseRuntime]:
    runtime = create_database_runtime(
        Settings(database_url=SecretStr(migrated_database))
    )
    try:
        yield runtime
    finally:
        await runtime.dispose()


async def alices_turn(
    runtime: DatabaseRuntime, outcome: MessageOutcome = MessageOutcome.ANSWERED
) -> tuple[ConversationId, MessageId, MessageId]:
    """alice's Conversation, her Question's ID, and her reply's ID."""
    owner = ALICE.context().user_id
    async with runtime.transaction() as connection:
        conversation = await start_conversation(
            connection, owner_id=owner, now=NOW, limits=LIMITS
        )
        asked, replied = await add_turn(
            connection,
            owner_id=owner,
            conversation_id=conversation.conversation_id,
            question=f"What does {MARKER} say?",
            reply=f"It says {MARKER}.",
            outcome=outcome,
            references=CITED if outcome is MessageOutcome.ANSWERED else (),
            now=NOW,
            limits=LIMITS,
        )
    return conversation.conversation_id, asked.message_id, replied.message_id


def path(
    conversation_id: ConversationId | UUID | str, message_id: MessageId | UUID | str
) -> str:
    """The feedback URL; a domain ID is written as its UUID."""
    conversation = getattr(conversation_id, "value", conversation_id)
    message = getattr(message_id, "value", message_id)
    return f"/v1/conversations/{conversation}/messages/{message}/feedback"


async def call(
    runtime: DatabaseRuntime,
    person: Person,
    method: str,
    url: str,
    body: Any = None,
    clock: Clock | None = None,
) -> httpx.Response:
    app = create_app(
        authenticator=Tokens(),
        feedback=DatabaseAnswerFeedback(runtime, clock=clock or Clock()),
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://t"
    ) as http:
        return await http.request(
            method,
            url,
            json=body,
            headers={
                "Authorization": f"Bearer {person.name}",
                "X-Request-ID": str(REQUEST_ID),
            },
        )


async def rows(runtime: DatabaseRuntime, table: sa.Table) -> list[dict[str, Any]]:
    async with runtime.transaction() as connection:
        records = (await connection.execute(sa.select(table))).mappings().all()
    return [dict(record) for record in records]


async def events(runtime: DatabaseRuntime) -> list[dict[str, Any]]:
    async with runtime.transaction() as connection:
        records = (
            (
                await connection.execute(
                    sa.select(audit_events).order_by(audit_events.c.occurred_at)
                )
            )
            .mappings()
            .all()
        )
    return [dict(record) for record in records]


def same_response(first: httpx.Response, second: httpx.Response) -> bool:
    """Status, body, and headers, apart from the date."""

    def shown(response: httpx.Response) -> tuple[Any, ...]:
        headers = sorted(
            (name, value) for name, value in response.headers.items() if name != "date"
        )
        return response.status_code, response.content, headers

    return shown(first) == shown(second)


# --- Success and update ---------------------------------------------------------------


async def test_the_owner_rates_an_answer_and_the_rating_is_audited(
    runtime: DatabaseRuntime,
) -> None:
    conversation_id, _, answer_id = await alices_turn(runtime)

    response = await call(
        runtime, ALICE, "PUT", path(conversation_id, answer_id), {"rating": "up"}
    )

    assert response.status_code == 200
    assert response.json() == {
        "message_id": str(answer_id.value),
        "rating": "up",
        "rated_at": "2026-12-01T09:01:00Z",
    }
    [stored] = await rows(runtime, message_feedback)
    assert (stored["user_id"], stored["rating"]) == (
        ALICE.context().user_id.value,
        "up",
    )
    [event] = await events(runtime)
    assert (event["action"], event["decision"], event["outcome"]) == (
        "message.rated",
        "allowed",
        "succeeded",
    )
    assert event["target_id"] == answer_id.value
    assert event["request_id"] == REQUEST_ID
    assert event["metadata"] == {"rating": "up"}


async def test_the_same_rating_again_changes_nothing(
    runtime: DatabaseRuntime,
) -> None:
    conversation_id, _, answer_id = await alices_turn(runtime)
    clock = Clock()
    first = await call(
        runtime, ALICE, "PUT", path(conversation_id, answer_id), {"rating": "up"}, clock
    )
    clock.now += timedelta(minutes=5)

    again = await call(
        runtime, ALICE, "PUT", path(conversation_id, answer_id), {"rating": "up"}, clock
    )

    assert again.status_code == 200
    assert again.json() == first.json()
    assert len(await rows(runtime, message_feedback)) == 1
    assert len(await events(runtime)) == 1


async def test_a_changed_rating_replaces_the_old_one_and_is_audited(
    runtime: DatabaseRuntime,
) -> None:
    conversation_id, _, answer_id = await alices_turn(runtime)
    clock = Clock()
    await call(
        runtime, ALICE, "PUT", path(conversation_id, answer_id), {"rating": "up"}, clock
    )
    clock.now += timedelta(minutes=5)

    changed = await call(
        runtime,
        ALICE,
        "PUT",
        path(conversation_id, answer_id),
        {"rating": "down"},
        clock,
    )

    assert changed.json()["rating"] == "down"
    assert changed.json()["rated_at"] == "2026-12-01T09:06:00Z"
    [stored] = await rows(runtime, message_feedback)
    assert stored["rating"] == "down"
    assert [event["metadata"] for event in await events(runtime)] == [
        {"rating": "up"},
        {"rating": "down"},
    ]


# --- Removal ----------------------------------------------------------------------


async def test_removing_a_rating_deletes_it_once_and_audits_once(
    runtime: DatabaseRuntime,
) -> None:
    conversation_id, _, answer_id = await alices_turn(runtime)
    await call(
        runtime, ALICE, "PUT", path(conversation_id, answer_id), {"rating": "down"}
    )

    removed = await call(runtime, ALICE, "DELETE", path(conversation_id, answer_id))
    again = await call(runtime, ALICE, "DELETE", path(conversation_id, answer_id))

    assert (removed.status_code, again.status_code) == (204, 204)
    assert await rows(runtime, message_feedback) == []
    [_, event] = await events(runtime)
    assert (event["action"], event["decision"]) == ("message.rating_removed", "allowed")
    assert event["metadata"] == {"rating": "down"}


# --- Ownership and invalid Answers --------------------------------------------------


async def test_another_users_answer_reads_exactly_like_a_missing_one(
    runtime: DatabaseRuntime,
) -> None:
    conversation_id, _, answer_id = await alices_turn(runtime)
    await call(
        runtime, ALICE, "PUT", path(conversation_id, answer_id), {"rating": "up"}
    )

    strangers = await call(
        runtime, BOB, "PUT", path(conversation_id, answer_id), {"rating": "down"}
    )
    missing = await call(
        runtime, BOB, "PUT", path(conversation_id, uuid4()), {"rating": "down"}
    )
    removal = await call(runtime, BOB, "DELETE", path(conversation_id, answer_id))

    assert strangers.status_code == 404
    assert strangers.json()["code"] == "answer_not_found"
    assert same_response(strangers, missing)
    assert removal.status_code == 404
    [stored] = await rows(runtime, message_feedback)
    assert stored["rating"] == "up"
    denied = [event for event in await events(runtime) if event["decision"] == "denied"]
    assert [event["action"] for event in denied] == [
        "message.rated",
        "message.rated",
        "message.rating_removed",
    ]
    assert {event["actor_id"] for event in denied} == {BOB.context().user_id.value}
    assert all(event["metadata"] == {} for event in denied)


@pytest.mark.parametrize("outcome", [MessageOutcome.ABSTAINED, MessageOutcome.FAILED])
async def test_a_reply_that_is_not_an_answer_cannot_be_rated(
    runtime: DatabaseRuntime, outcome: MessageOutcome
) -> None:
    conversation_id, _, reply_id = await alices_turn(runtime, outcome)

    response = await call(
        runtime, ALICE, "PUT", path(conversation_id, reply_id), {"rating": "up"}
    )

    assert (response.status_code, response.json()["code"]) == (404, "answer_not_found")
    assert await rows(runtime, message_feedback) == []


async def test_a_question_and_an_answer_under_another_conversation_cannot_be_rated(
    runtime: DatabaseRuntime,
) -> None:
    conversation_id, question_id, answer_id = await alices_turn(runtime)
    other_conversation, _, _ = await alices_turn(runtime)

    question = await call(
        runtime, ALICE, "PUT", path(conversation_id, question_id), {"rating": "up"}
    )
    elsewhere = await call(
        runtime, ALICE, "PUT", path(other_conversation, answer_id), {"rating": "up"}
    )

    assert (question.status_code, elsewhere.status_code) == (404, 404)
    assert await rows(runtime, message_feedback) == []


@pytest.mark.parametrize(
    ("url", "body"),
    [
        (path("not-a-uuid", uuid4()), {"rating": "up"}),
        (path(uuid4(), f"{{{uuid4()}}}"), {"rating": "up"}),
        (path(uuid4(), uuid4()), {"rating": "meh"}),
        (path(uuid4(), uuid4()), {"rating": "up", "weight": 5}),
        (path(uuid4(), uuid4()), {"rating": True}),
        (path(uuid4(), uuid4()), {}),
    ],
)
async def test_a_malformed_request_is_refused_before_any_sql(
    runtime: DatabaseRuntime, url: str, body: Any
) -> None:
    response = await call(runtime, ALICE, "PUT", url, body)

    assert response.status_code == 422
    assert await events(runtime) == []


async def test_a_caller_without_the_role_changes_nothing(
    runtime: DatabaseRuntime,
) -> None:
    conversation_id, _, answer_id = await alices_turn(runtime)

    response = await call(
        runtime, MANAGER, "PUT", path(conversation_id, answer_id), {"rating": "up"}
    )

    assert response.status_code == 403
    assert await rows(runtime, message_feedback) == []
    assert await events(runtime) == []


# --- Deletion policy -----------------------------------------------------------------


async def test_a_deleted_conversation_cannot_be_rated_and_its_ratings_go_with_it(
    runtime: DatabaseRuntime,
) -> None:
    conversation_id, _, answer_id = await alices_turn(runtime)
    await call(
        runtime, ALICE, "PUT", path(conversation_id, answer_id), {"rating": "up"}
    )
    async with runtime.transaction() as connection:
        await delete_conversation(
            connection,
            owner_id=ALICE.context().user_id,
            conversation_id=conversation_id,
            now=NOW + timedelta(minutes=2),
        )

    rated = await call(
        runtime, ALICE, "PUT", path(conversation_id, answer_id), {"rating": "down"}
    )
    removed = await call(runtime, ALICE, "DELETE", path(conversation_id, answer_id))
    assert (rated.status_code, removed.status_code) == (404, 404)

    # The purge removes the Conversation's rows; its ratings cascade with them.
    async with runtime.transaction() as connection:
        await connection.execute(
            sa.delete(conversations).where(
                conversations.c.conversation_id == conversation_id.value
            )
        )
    assert await rows(runtime, message_feedback) == []


async def test_a_conversation_past_its_retention_cannot_be_rated(
    runtime: DatabaseRuntime,
) -> None:
    conversation_id, _, answer_id = await alices_turn(runtime)
    expired = Clock()
    expired.now = NOW + LIMITS.retention

    response = await call(
        runtime,
        ALICE,
        "PUT",
        path(conversation_id, answer_id),
        {"rating": "up"},
        expired,
    )

    assert response.status_code == 404


# --- Privacy and no promotion ------------------------------------------------------


async def test_ratings_hold_no_text_and_promote_nothing(
    runtime: DatabaseRuntime,
) -> None:
    conversation_id, _, answer_id = await alices_turn(runtime)
    jobs_before = await rows(runtime, jobs)

    await call(
        runtime, ALICE, "PUT", path(conversation_id, answer_id), {"rating": "down"}
    )
    listed = await call(runtime, ALICE, "GET", path(conversation_id, answer_id))

    # No route reads ratings back, so no count or other User's rating leaks.
    assert listed.status_code == 405
    assert MARKER not in str(await events(runtime))
    assert await rows(runtime, evaluation_runs) == []
    assert await rows(runtime, jobs) == jobs_before


# --- Concurrency ----------------------------------------------------------------------


async def test_the_same_rating_sent_twice_at_once_is_stored_and_audited_once(
    runtime: DatabaseRuntime,
) -> None:
    conversation_id, _, answer_id = await alices_turn(runtime)
    url = path(conversation_id, answer_id)

    first, second = await asyncio.gather(
        call(runtime, ALICE, "PUT", url, {"rating": "up"}),
        call(runtime, ALICE, "PUT", url, {"rating": "up"}),
    )

    assert (first.status_code, second.status_code) == (200, 200)
    assert len(await rows(runtime, message_feedback)) == 1
    assert len(await events(runtime)) == 1


async def test_a_rating_waits_for_a_deletion_in_progress_and_then_finds_nothing(
    runtime: DatabaseRuntime,
) -> None:
    conversation_id, _, answer_id = await alices_turn(runtime)
    owner = ALICE.context().user_id
    later = NOW + timedelta(minutes=1)

    async with runtime.transaction() as deleting:
        await delete_conversation(
            deleting, owner_id=owner, conversation_id=conversation_id, now=later
        )

        async def rate() -> object:
            async with runtime.transaction() as rating:
                return await rate_answer(
                    rating,
                    owner_id=owner,
                    conversation_id=conversation_id,
                    message_id=answer_id,
                    rating=MessageRating.UP,
                    now=later,
                )

        waiting = asyncio.create_task(rate())
        await asyncio.sleep(0.3)
        # The share lock waits on the deletion's row lock.
        assert not waiting.done()
    # The deletion committed; the rating rereads the row and sees it deleted.
    assert await waiting is None
    assert await rows(runtime, message_feedback) == []
```

**Перевірка:** запустіть його проти своєї тестової бази (URL — у кроці 10). Усі 20 тестів проходять. Потім ламайте код навмисно, по одній зміні, з `PYTHONDONTWRITEBYTECODE=1`, щоб Python не взяв застарілий скомпільований файл:

| Приберіть з `conversations.py` | Тести, які мають упасти |
|---|---|
| Рядок `where=` в upsert | Два тести «та сама оцінка» |
| `.with_for_update(read=True, of=conversations)` | Тест «чекає на видалення» |
| Рядок `messages.c.outcome == ...` | Обидва тести «не Відповідь» |
| Рядок `_live(...)` | П'ять тестів власності й видалення |

Повертайте кожен рядок, коли побачите падіння.

## Крок 9 — Оновити архітектуру і модель загроз

**Без коду в цьому кроці.**

Документація має казати те, що тепер робить код. Зробіть ці зміни.

У `docs/architecture.md` після абзацу про `DELETE /v1/conversations/{conversation_id}` (він закінчується на «Conversation was deleted, missing, or another User's.») додайте:

```text
`PUT` and `DELETE /v1/conversations/{conversation_id}/messages/{message_id}/feedback`
require `manage_own_conversations` before they parse either ID, and rate or
unrate through `DatabaseAnswerFeedback` (`answering.feedback_store`). Only an
Answer in the caller's own live Conversation can be rated; every other case
answers the same 404. The same rating twice changes nothing, and no rating
is copied into evaluation or training data.
```

У тому самому файлі замініть рядок `message_feedback` у таблиці обмежень на:

```text
| `message_feedback` | One rating per `(message_id, user_id)`, replaced when the same User rates again; through the API only the owner rates, and only an Answer; removed with its Message. |
```

У `docs/threat-model.md`, у рядку аудиту таблиці засобів захисту, замініть «Seven actions write one `audit_events` row each: a grant change, a rating, a Conversation deletion» на:

```text
Eight actions write one `audit_events` row each: a grant change, a rating or its removal (`denied` when the Answer is not the caller's), a Conversation deletion
```

У списку «Known gaps» замініть пункт, що починається з «`rate_message` and `load_message_feedback` take a Message ID», на:

```text
- `rate_message` and `load_message_feedback` still take a Message ID with no owner check, so only system code may call them. The feedback routes use `rate_answer` and `remove_rating`, which accept only the caller's own live Answer and answer one 404 for every other case. A rating waits for as long as another transaction holds its Conversation's row lock, and each refused attempt writes one `denied` audit row, with no limit until M09-T10. No route gives a client a Message ID yet: `/v1/questions` does not store its turns, and Open WebUI's thumbs stay in Open WebUI.
```

а в пункті про телеметрію замініть «Ratings and migration steps carry no request ID until an HTTP entry point passes one» на:

```text
Migration steps carry no request ID until an HTTP entry point passes one; a rating through the API carries its request's ID
```

**Перевірка:** `make docs-check` проходить.

## Крок 10 — Запустити перевірки

**Без коду в цьому кроці.**

Запускайте в такому порядку, від вузького до широкого. Використовуйте власну тестову базу і запускайте проти неї лише одну інтеграційну команду за раз, бо два прогони на одній базі псують міграції одне одному.

```bash
export KNOWLEDGE_SERVICE_TEST_DATABASE_URL=postgresql+psycopg://test_user:test_password@localhost:5433/knowledge_service_test
uv run pytest -q tests/test_answer_feedback_integration.py
make format-check lint typecheck docs-check
make test-unit
make test-integration
```

**Перевірка:** усе проходить, а вузький файл показує 20 passed. Тоді попросіть `finish-lesson` перевірити урок і записати докази.

## Контрольний список

- [ ] `message.rating_removed` є в `AuditAction`, в обмеженні перевірки схеми і в міграції, чий відкат не прибирає записаних прибирань.
- [ ] Оцінити чи прибрати оцінку можна лише для Відповіді у власній живій Розмові того, хто викликає; кожен інший випадок дає той самий 404.
- [ ] Та сама оцінка двічі нічого не пише, зберігає перший `rated_at` і не записує нової події.
- [ ] Нова або змінена оцінка записує одну подію `message.rated`; прибирання записує одну подію `message.rating_removed` з прибраною оцінкою; відмовлена спроба записує одну подію `denied`.
- [ ] Оцінка не може потрапити на Розмову, видалення якої закомітилося першим.
- [ ] Маршрути перевіряють токен, потім роль, потім ID, потім тіло.
- [ ] Відповіді містять лише власну оцінку того, хто викликає, і жодна оцінка не потрапляє в прогони оцінювання, Evaluation Datasets чи Jobs.
- [ ] 20 нових HTTP-тестів проходять, і кожен захист валить свої тести, коли його прибрати.
- [ ] Архітектура і модель загроз описують нові маршрути та їхні обмеження.
- [ ] Форматування, лінт, типи, документація, юніт- та інтеграційні перевірки проходять.

Коли все запрацює або щось упаде, надішліть свій код чи вивід помилки, і ми розберемо його разом.

## Питання для роздумів

1. Користувач оцінює Відповідь, відповідь сервера губиться в мережі, і браузер надсилає той самий запит знову. Що лежить у базі після цього, скільки рядків аудиту, і який рядок коду це забезпечує?
2. Запит на оцінку скасовано після того, як PostgreSQL закомітив, але до того, як відповідь дійшла до браузера. Що бачить Користувач, що збережено, і що станеться, якщо натиснути той самий «палець» ще раз?
3. Припустімо, `rate_answer` кидав би виняток на «не ваша Відповідь», а не повертав `None`. Який запис тихо зник би, і чому?
4. Без блокування `FOR SHARE` оцінка і видалення Розмови могли б закомітитися в будь-якому порядку. Опишіть один порядок, що лишає оманливий рядок аудиту, і поясніть, чому очищення не виправляє цього повністю.
5. Який один тест упав би першим, якби пізніша зміна дозволила bob оцінити Відповідь alice? А який — якби хтось зробив так, що повторна оцінка пише новий `rated_at`?
6. Які докази показали б, що цей дизайн хибний? Наприклад: що, як власники продукту захочуть рахувати оцінки всіх Користувачів або побудувати чергу перегляду з Відповідей з «пальцем униз»? Що б ви змінили, і що має лишитися правдою про перегляд перед будь-яким використанням у навчанні?
