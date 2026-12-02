# M09-T09 — Record thumbs feedback

Task: [M09-T09 — Record thumbs feedback](../curriculum/milestones/M09-product-interfaces/M09-T09-record-thumbs-feedback.md)

## What you will do

This lesson lets a User put a thumbs up or thumbs down on one of their own Answers over HTTP, change it, and take it back. The database table for ratings has existed since M02-T09, but nothing outside the tests could write to it, and its one writer, `rate_message`, never checked who owned the Message. After this lesson, two routes do that work safely, and every change leaves one audit row.

A concrete example. alice asked a question in Conversation `c1`, and the service stored the Question as Message `q1` and its Answer as Message `a1`:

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

This lesson includes coding. Steps 2 to 8 change code or tests; Steps 1, 9, and 10 are reading, documentation, and running checks.

| What the task asks | Where it is done |
|---|---|
| One positive or negative rating per owned Answer | Block 1; Steps 3 and 6 |
| Idempotent change behaviour | Block 2; Step 3 |
| Audit event | Blocks 3 and 5; Steps 2 and 3 |
| No automatic training or evaluation promotion | Block 6; Steps 4 and 8 |
| HTTP tests: ownership, invalid Answer, update, deletion policy, aggregate privacy | Step 8 |
| Real infrastructure where its behaviour is under test | Step 8 (PostgreSQL for the upsert, the locks, and the cascade) |
| Replay and cancellation explicit | Blocks 2 and 4 |
| Explain what would falsify the design | Reflection questions |

Terms this lesson needs:

- **Answer:** an assistant Message whose outcome is `answered`, so it cites Chunks. A reply that abstained or failed is a Message, but not an Answer.
- **Owned Answer:** an Answer inside a Conversation whose owner is the caller, which is not deleted and not past its retention deadline. The retention deadline is the moment a Conversation expires, 30 days after it opens by default.
- **Idempotent:** sending the same request twice has the same effect as sending it once, like pressing a lift button twice.
- **Upsert:** one SQL statement that inserts a row, or updates it if a row with the same key already exists. PostgreSQL spells it `INSERT ... ON CONFLICT ... DO UPDATE`.
- **Row lock:** a mark PostgreSQL puts on a row inside a transaction, so another transaction that wants a conflicting lock on that row waits until the first one ends.

## Before you begin

The code in this lesson is short, but each line depends on a choice. Each block below shows the situation, what happens without the choice, the database fact behind it, and the fix.

### 1. Only an owned Answer can be rated, and every other case reads the same

**The situation.** alice has Conversation `c1` with the Question `q1` and its Answer `a1`. bob learns the ID `a1`, perhaps from a shared screenshot, and sends a rating for it.

**What happens with today's code.** The only writer is `rate_message`. It takes a Message ID and a User ID, and nothing else:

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

| Moment | bob | The database |
|---|---|---|
| 1 | Rates `a1` as `down` | The foreign key only checks that `a1` exists, so the row is written |
| 2 | Rates a made-up ID | The foreign key refuses the row, and the request fails with an error |

**The hidden basic fact.** A foreign key checks that a row exists, never who it belongs to. So bob's rating of alice's Answer succeeds, and the two different results tell bob which IDs are real. The threat model already lists this as a known gap.

**How bad it is here.** No route calls `rate_message` today, so nothing leaks yet. The two routes of this lesson would leak at once if they called it.

**The fix.** A new check, `_owned_answer`, finds the Message only through the caller's own live Conversation, with both IDs from the path, and only when it is an Answer:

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

`_live`, the filter that already exists, adds "this Conversation ID, this owner, not deleted, not past the deadline". Every reason a Message is not rateable ends the same way: no row, so the route answers one 404, `answer_not_found`.

| Case | Result |
|---|---|
| alice's Answer in alice's live Conversation | Rateable |
| bob's request for alice's Answer | 404 |
| alice's own Question `q1` | 404 |
| An abstained or failed reply | 404 |
| `a1` sent with the ID of a different Conversation | 404 |
| A deleted Conversation, or one past its deadline | 404 |
| A made-up ID | 404 |

An analogy: a cloakroom hands back a coat only for the matching ticket and the matching person. Whether the coat is missing or belongs to someone else, the attendant says the same thing: "no coat for you".

### 2. The same rating twice writes nothing

**The situation.** alice's browser sends `{"rating": "up"}` twice, because alice double-clicked or a retry fired after a slow network.

**What happens with a plain upsert.** `rate_message` updates the row every time, even when nothing changed:

| Moment | Request 1 | Request 2 | Row and audit log |
|---|---|---|---|
| 09:01:00 | Writes `up` | | `up` at 09:01:00; 1 event |
| 09:01:02 | | Writes `up` again | `up` at 09:01:02; 2 events |

The row moved its time and the log says alice rated twice. Anyone counting ratings later counts double.

**The hidden basic fact.** `ON CONFLICT DO UPDATE` can carry a `WHERE`. When the existing row fails that condition, PostgreSQL leaves the row alone, and `RETURNING` gives back no row at all. That empty result is how the code learns "nothing changed" without a second query racing the first.

```sql
INSERT INTO message_feedback (message_id, user_id, rating, rated_at)
VALUES (:a1, :alice, 'up', :now)
ON CONFLICT (message_id, user_id) DO UPDATE
  SET rating = excluded.rating, rated_at = excluded.rated_at
  WHERE message_feedback.rating != excluded.rating
RETURNING message_feedback.rating;
```

| Stored before | Sent | Row after | `RETURNING` | Audit event |
|---|---|---|---|---|
| nothing | `up` | inserted `up` | `up` | one |
| `up` | `up` | unchanged | no row | none |
| `up` | `down` | updated to `down` | `down` | one |

**What concurrency does.** When two identical requests arrive at once, the second one waits on the first one's row lock. After the first commits, the second sees `up` and its `WHERE` is false, so it writes nothing. A test sends both at once and checks for exactly one row and one event.

**Was and became.**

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

An analogy: a light switch that is already on stays on when you press "on" again, and the electrician's log does not get a new line.

### 3. A refused attempt is audited, so the store returns None instead of raising

**The situation.** bob probes ten random Message IDs. Security review later wants to see that someone tried.

**What would happen if the store raised an exception.** `DatabaseAnswerFeedback` opens a transaction with `runtime.transaction()`. When an exception leaves that block, the transaction rolls back.

| Moment | Inside the transaction | After |
|---|---|---|
| 1 | The check finds no owned Answer | |
| 2 | A `denied` audit row is inserted | |
| 3 | An exception is raised | Rollback: the `denied` row is gone |

**The hidden basic fact.** A rollback removes every write in the transaction, the audit row included. So the "not found" result must be a return value, `None` from `rate_answer` and `False` from `remove_rating`, and the route turns it into the 404 after the commit. `delete_conversation` already works this way and returns `False`.

**How bad it is here.** Without this, every probing attempt would leave no trace. The cost of the fix is that every refused attempt writes one row. Rate limits arrive in M09-T10.

### 4. A rating waits for a deletion in progress

**The situation.** alice deletes Conversation `c1` in one tab while alice rates `a1` in another.

**What happens without a lock.**

| Moment | Deletion | Rating | What others see |
|---|---|---|---|
| 1 | Sets `deleted_at` on `c1`, not committed | | `c1` is live |
| 2 | | Reads `c1`: still live | `c1` is live |
| 3 | Commits | | `c1` is deleted |
| 4 | | Writes the rating and an `allowed` event, commits | A rating on a deleted Conversation |

The purge later removes the rating with the Message, so the harm is small. But the audit log says "allowed" for something that happened after the deletion.

**The hidden basic fact.** `SELECT ... FOR SHARE` takes a shared lock on the rows it reads. An `UPDATE` of the same row needs a stronger lock, so one of them waits for the other. Under READ COMMITTED, the project's isolation level, a locking read that had to wait reads the row again once the other transaction commits, and applies its `WHERE` to the new version.

```sql
SELECT messages.message_id
FROM messages JOIN conversations ON conversations.conversation_id = messages.conversation_id
WHERE conversations.conversation_id = :c1 AND conversations.owner_id = :alice
  AND conversations.deleted_at IS NULL AND conversations.retention_deadline > :now
  AND messages.message_id = :a1 AND messages.role = 'assistant'
  AND messages.outcome = 'answered'
FOR SHARE OF conversations;
```

In SQLAlchemy this is `.with_for_update(read=True, of=conversations)`: `read=True` makes it `FOR SHARE`, and `of=` locks only the Conversation row.

| Moment | Deletion | Rating with `FOR SHARE` |
|---|---|---|
| 1 | Holds the row lock on `c1`, not committed | |
| 2 | | Waits for the lock |
| 3 | Commits | Reads `c1` again: `deleted_at` is set, no row; returns `None`, so 404 |

If the rating takes the lock first, the deletion waits until the rating commits instead. Either order gives a true log. A test holds a deletion open, checks that the rating is still waiting, then commits and checks for `None`.

An analogy: a librarian will not shelve a returned book on a shelf that a colleague is removing right now; they wait, look again, and see the shelf is gone.

### 5. A new audit action needs a migration

Removing a rating is a different action from setting one, so it gets its own name, `message.rating_removed`. The database checks every action name against a fixed list, the check constraint `ck_audit_events_action`. A new name in Python alone would make the insert fail. So the lesson changes three places together: the `AuditAction` enum, the constraint in `persistence/schema.py`, and a new Alembic migration that replaces the constraint. Its downgrade refuses to run once a removal is recorded, because the audit log is never rewritten to make a downgrade fit, as in M09-T02.

### 6. Private, and only a signal

A rating response holds the caller's own rating and nothing else: no count, no other User's rating, no user ID. No route reads ratings back, so there is no aggregate to leak. Audit metadata holds only the word `up` or `down`. The glossary in `CONTEXT.md` calls a rating a Feedback Signal, which "requires review before any evaluation or training use". So nothing in this lesson copies a rating into an evaluation run, an Evaluation Dataset, or a Job, and a test checks that those tables stay unchanged.

### Known limits

- **No client has a Message ID yet.** `/v1/questions` streams an Answer but does not store the turn, so no client learns `a1`. The routes work today on turns stored by `add_turn`, as the tests do. Open WebUI's thumbs stay inside Open WebUI.
- **A rating can wait.** It waits as long as another transaction holds its Conversation's row lock. The project sets no lock timeout.
- **Refused attempts are unbounded.** Each one writes a `denied` row; M09-T10 adds rate limits.
- **Duplicate JSON keys.** `{"rating": "up", "rating": "down"}` stores `down`, the last value, as every other body in the API does.

## Step 1 — Read and predict

**No coding in this step.**

This step makes sure you can see the gap before closing it. Open `src/knowledge_service/persistence/conversations.py` and read `rate_message`, then `delete_conversation`. Open `src/knowledge_service/api_routes.py` and find the two feedback rows marked `_PLANNED` with task `M09-T09`.

Predict, then check yourself against blocks 1 and 3:

- What does `rate_message` do when bob sends alice's Message ID?
- Why does `delete_conversation` return `False` instead of raising when nothing was deleted?

**Check:** you can explain both answers in one sentence each.

## Step 2 — Add the audit action and its migration

**Coding step.**

**In plain words.** The audit log only accepts action names from a fixed list, in Python and in the database. This step adds one name for "a rating was removed" to both lists. After it, the database will accept the row that Step 3 writes.

| File | Change |
|---|---|
| `src/knowledge_service/audit.py` | One enum member |
| `src/knowledge_service/persistence/schema.py` | One name in the check constraint |
| `migrations/versions/c5d6e7f8a9b0_rating_removal.py` | New file: replaces the constraint |

In `src/knowledge_service/audit.py`, at the end of `AuditAction`:

```python
    SOURCE_DISABLED = "source.disabled"
    MESSAGE_RATING_REMOVED = "message.rating_removed"
```

In `src/knowledge_service/persistence/schema.py`, end the list in `ck_audit_events_action` like this:

```python
        " 'source.updated', 'source.enabled', 'source.disabled',"
        " 'message.rating_removed')",
        name="ck_audit_events_action",
```

Create `migrations/versions/c5d6e7f8a9b0_rating_removal.py`. It follows `a3b4c5d6e7f8_source_administration.py` and revises the current head, `b4c5d6e7f8a9`:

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

**Check:** `.venv/bin/alembic heads` prints `c5d6e7f8a9b0 (head)`. The migration tests run in Step 10.

## Step 3 — Rate and unrate an owned Answer in the database

**Coding step.**

**In plain words.** These two functions are the heart of the lesson. One sets the owner's rating of their Answer, writing only when the rating changes; the other removes it. Both first check that the Message is the caller's own Answer, and record one audit row for a change or for a refused attempt. After this step the rules from blocks 1 to 4 hold for any caller, HTTP or not.

| Function | Does |
|---|---|
| `rate_answer` | Returns the stored rating, or `None` when it is not an owned Answer |
| `remove_rating` | Returns `True`, or `False` when it is not an owned Answer |
| `_owned_answer` | The check from block 1, with the lock from block 4 |
| `_record_rating_event` | One audit row: `allowed` with the rating, or `denied` without one |
| `_request` | Refuses a request ID that is not a `UUID` |

All of this goes into `src/knowledge_service/persistence/conversations.py`. The file already imports everything it needs.

First add the new promise to the module docstring, after the "Feedback is audited" bullet:

```python
- **One rating per owned Answer.** `rate_answer` and `remove_rating` act
  only on an Answer in the owner's live Conversation; anything else, a
  Question, an abstained reply, or another User's Answer, reads as missing.
  The same rating twice writes nothing and records nothing; a change or a
  removal records one event. A refused attempt records one `denied` event.
```

and name the two new functions in its first sentence:

```python
The answering flow uses only the owner-scoped functions: `start_conversation`,
`add_message`, `add_turn`, `read_conversation`, `delete_conversation`,
`rate_answer`, and `remove_rating`.
```

Then add the functions after `delete_conversation` and before `_live`:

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

Three details worth seeing in the code:

- In the "nothing changed" branch, the stored row is read back and returned. Its `rated_at` is the old time, so a repeated request gets exactly the first response. The upsert locked that row, so a removal cannot delete it in between.
- `_owned_answer` checks the type of `message_id` before any SQL, as `_owner` and `_id` already do for the other two IDs.
- `remove_rating` records the rating it removed, read through `RETURNING`, so the log says what was taken back.

**Check:** `.venv/bin/ruff check src` and `.venv/bin/pyright` both pass.

## Step 4 — Give the app a feedback store

**Coding step.**

**In plain words.** The routes must not open transactions themselves. This small class does it: each call opens one transaction, calls the function from Step 3 with the current time, and commits the rating and its audit row together. It is a separate class from the Conversation store, so the existing test fakes for deletion stay valid.

Create `src/knowledge_service/answering/feedback_store.py`:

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

The `clock` argument lets tests move time by hand, as `DatabaseConversationStore` does.

**Check:** `.venv/bin/pyright` passes.

## Step 5 — Add the request and response shapes

**Coding step.**

**In plain words.** These two models are what the HTTP client sends and gets back. The request accepts exactly one field with one of two words, and refuses anything else. The response holds the caller's own rating and nothing that could describe other Users.

In `src/knowledge_service/contracts.py`, add `Literal` to the `typing` import:

```python
from typing import Annotated, Literal
```

and add at the end of the file:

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

`_STRICT_BODY` already exists: `extra="forbid"` refuses `{"rating": "up", "weight": 5}`, and `strict=True` refuses `true` where a string belongs.

**Check:** `.venv/bin/ruff check src` passes.

## Step 6 — Serve the two routes

**Coding step.**

**In plain words.** These routes turn an HTTP request into one call to the feedback store. They check, in this order: who the caller is, whether their role lets them manage their own Conversations, whether both IDs are spelled as UUIDs, and only then read the body. A "not yours" result becomes the same 404 every time.

| Order | Check | Refusal |
|---|---|---|
| 1 | Token | 401 |
| 2 | Role `manage_own_conversations` | 403 |
| 3 | Both IDs in canonical UUID spelling | 422 |
| 4 | Body (PUT only), at most 64 KiB | 413 or 422 |
| 5 | Store wired | 503 `feedback_unavailable` |
| 6 | Owned Answer | 404 `answer_not_found` |

All edits are in `src/knowledge_service/app.py`. Add to the imports:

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

Add the port, after `ConversationStore`:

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

Add the parameter to `create_app`, after `conversations`:

```python
    conversations: ConversationStore | None = None,
    feedback: AnswerFeedback | None = None,
```

Add the two routes right after `delete_own_conversation`:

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

Add the two refusals next to `_jobs_unavailable`, at module level:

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

Then mark both feedback rows in `src/knowledge_service/api_routes.py` as served: change `_PLANNED` to `_SERVED` in the two rows whose task is `"M09-T09"`.

Finally wire the real store in `src/knowledge_service/service.py`:

```python
from knowledge_service.answering.feedback_store import DatabaseAnswerFeedback
```

```python
        conversations=DatabaseConversationStore(runtime),
        feedback=DatabaseAnswerFeedback(runtime),
```

**Check:** `.venv/bin/pyright` passes. Running `.venv/bin/python -m pytest -q tests/test_api_routes.py` fails on the documented error statuses, which Step 7 fixes.

## Step 7 — Update the existing route tests

**Coding step.**

**In plain words.** Two test files check every served route: one checks the error statuses each route documents, the other checks that each route admits exactly the right roles and reads no body before the role. Both need to know about the new routes and a fake feedback store.

In `tests/test_api_routes.py`, add to `ROUTE_ERRORS`:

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

In `tests/test_app_authentication.py`, five edits. Read `PUT` bodies too in the before-the-role test:

```python
WITH_BODY = [route for route, _ in PROTECTED if route[0] in ("POST", "PATCH", "PUT")]
```

Give the PUT route a valid body in `BODIES`:

```python
    (
        "PUT",
        "/v1/conversations/{conversation_id}/messages/{message_id}/feedback",
    ): {"rating": "up"},
```

Add a fake store before `class Reading`:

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

Wire it in `full_app`, a new last parameter `feedback: Rating | None = None` and:

```python
        feedback=feedback or Rating(),
```

and in `test_each_protected_route_admits_exactly_the_roles_that_permit_it`, create `Rating()`, pass it, fill `{message_id}`, and count its calls:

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

**Check:** `.venv/bin/python -m pytest -q tests/test_api_routes.py tests/test_app_authentication.py` passes.

## Step 8 — Write the HTTP tests against PostgreSQL

**Coding step.**

**In plain words.** This file sends real HTTP requests to the app, which talks to a real PostgreSQL database. It covers each case the task names: ownership, a Message that is not an Answer, a change, a removal, a deleted Conversation, privacy, and that nothing is promoted. Two tests start requests at the same time, because the upsert and the lock only show their worth under concurrency.

| Test group | What it proves |
|---|---|
| Success and update | The response, the row, and the audit row; same rating twice changes nothing; a change is one more event |
| Removal | Removed once, audited once, a second removal is a quiet 204 |
| Ownership and invalid Answers | bob gets byte-identical 404s; Questions, abstained and failed replies, and mismatched IDs are 404; malformed input is 422 with no SQL; no role is 403 |
| Deletion policy | A deleted or expired Conversation is 404; the ratings cascade when its rows are purged |
| Privacy and no promotion | No GET route; no Message text in audit rows; no evaluation run or Job appears |
| Concurrency | Two identical PUTs at once store and audit once; a rating waits for an open deletion and then finds nothing |

Create `tests/test_answer_feedback_integration.py`:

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

**Check:** run it against your test database (see Step 10 for the URL). All 20 tests pass. Then break it on purpose, one at a time, with `PYTHONDONTWRITEBYTECODE=1` set so Python does not reuse a stale compiled file:

| Remove from `conversations.py` | Tests that must fail |
|---|---|
| The `where=` line of the upsert | The two "same rating" tests |
| `.with_for_update(read=True, of=conversations)` | The "waits for a deletion" test |
| The `messages.c.outcome == ...` line | Both "not an answer" tests |
| The `_live(...)` line | Five ownership and deletion tests |

Restore each line after you see the failure.

## Step 9 — Update the architecture and threat model

**No coding in this step.**

The docs must say what the code now does. Make these four edits.

In `docs/architecture.md`, after the paragraph about `DELETE /v1/conversations/{conversation_id}` (it ends with "Conversation was deleted, missing, or another User's."), add:

```text
`PUT` and `DELETE /v1/conversations/{conversation_id}/messages/{message_id}/feedback`
require `manage_own_conversations` before they parse either ID, and rate or
unrate through `DatabaseAnswerFeedback` (`answering.feedback_store`). Only an
Answer in the caller's own live Conversation can be rated; every other case
answers the same 404. The same rating twice changes nothing, and no rating
is copied into evaluation or training data.
```

In the same file, replace the `message_feedback` row of the constraints table with:

```text
| `message_feedback` | One rating per `(message_id, user_id)`, replaced when the same User rates again; through the API only the owner rates, and only an Answer; removed with its Message. |
```

In `docs/threat-model.md`, in the audit row of the controls table, replace "Seven actions write one `audit_events` row each: a grant change, a rating, a Conversation deletion" with:

```text
Eight actions write one `audit_events` row each: a grant change, a rating or its removal (`denied` when the Answer is not the caller's), a Conversation deletion
```

In the "Known gaps" list, replace the bullet that starts with "`rate_message` and `load_message_feedback` take a Message ID" with:

```text
- `rate_message` and `load_message_feedback` still take a Message ID with no owner check, so only system code may call them. The feedback routes use `rate_answer` and `remove_rating`, which accept only the caller's own live Answer and answer one 404 for every other case. A rating waits for as long as another transaction holds its Conversation's row lock, and each refused attempt writes one `denied` audit row, with no limit until M09-T10. No route gives a client a Message ID yet: `/v1/questions` does not store its turns, and Open WebUI's thumbs stay in Open WebUI.
```

and, in the telemetry bullet, replace "Ratings and migration steps carry no request ID until an HTTP entry point passes one" with:

```text
Migration steps carry no request ID until an HTTP entry point passes one; a rating through the API carries its request's ID
```

**Check:** `make docs-check` passes.

## Step 10 — Run the gates

**No coding in this step.**

Run them in this order, narrow first. Use a test database of your own, and run one integration command at a time against it, because two runs on one database corrupt each other's migrations.

```bash
export KNOWLEDGE_SERVICE_TEST_DATABASE_URL=postgresql+psycopg://test_user:test_password@localhost:5433/knowledge_service_test
uv run pytest -q tests/test_answer_feedback_integration.py
make format-check lint typecheck docs-check
make test-unit
make test-integration
```

**Check:** everything passes, and the narrow file reports 20 passed. Then ask for `finish-lesson` to verify the lesson and record the evidence.

## Completion checklist

- [ ] `message.rating_removed` exists in `AuditAction`, in the schema's check constraint, and in a migration whose downgrade refuses to drop recorded removals.
- [ ] Only an Answer in the caller's own live Conversation can be rated or unrated; every other case answers the same 404.
- [ ] The same rating twice writes nothing, keeps the first `rated_at`, and records no new event.
- [ ] A new or changed rating records one `message.rated` event; a removal records one `message.rating_removed` event with the removed rating; a refused attempt records one `denied` event.
- [ ] A rating cannot land on a Conversation whose deletion committed first.
- [ ] The routes check the token, then the role, then the IDs, then the body.
- [ ] Responses hold only the caller's own rating, and no rating reaches evaluation runs, Evaluation Datasets, or Jobs.
- [ ] The 20 new HTTP tests pass, and each guard fails its tests when removed.
- [ ] Architecture and threat model describe the new routes and their limits.
- [ ] Format, lint, types, docs, unit, and integration checks pass.

When you have it working, or when something fails, share your code or the error output and I will review it with you.

## Reflection questions

1. A User rates an Answer, the response is lost on the network, and the browser sends the same request again. What does the database hold afterwards, how many audit rows are there, and which line of the code makes that true?
2. A rating request is cancelled after PostgreSQL committed but before the response reached the browser. What does the User see, what is stored, and what happens if they press the same thumb again?
3. Suppose `rate_answer` raised an exception for "not your Answer" instead of returning `None`. Which record would quietly disappear, and why?
4. Without the `FOR SHARE` lock, a rating and a Conversation deletion could commit in either order. Describe one order that leaves a misleading audit row, and say why the purge does not fully fix it.
5. Which single test would fail first if a later change let bob rate alice's Answer? Which would fail if someone made a repeated rating write a new `rated_at`?
6. What evidence would show this design is wrong? For example: what if product owners want to count ratings across Users, or want a review queue built from thumbs-down Answers? What would you change, and what must stay true about review before any training use?
