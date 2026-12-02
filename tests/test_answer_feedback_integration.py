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
                    # Events of one test share a time; a UUIDv7 ID keeps their order.
                    sa.select(audit_events).order_by(
                        audit_events.c.occurred_at, audit_events.c.event_id
                    )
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
