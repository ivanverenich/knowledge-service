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
