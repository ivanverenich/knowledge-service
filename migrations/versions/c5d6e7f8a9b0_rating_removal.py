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
