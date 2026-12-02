# M09-T09 — Record thumbs feedback evidence

Completed: 2026-12-02.

## Invariant

A User can rate, change, and remove a rating only on their own Answer: an
assistant Message with outcome `answered`, inside the caller's live
Conversation (owner from the token, not deleted, before its retention
deadline). Every other case answers the same 404 `answer_not_found`. The same
rating twice writes nothing and records nothing; a new or changed rating, a
removal, and a refused attempt each record exactly one audit event in the
same transaction as the change. A rating is only a Feedback Signal: nothing
copies it into an evaluation run, an Evaluation Dataset, a Job, or training
data.

## Owners

- Authorization: the routes in `app.py`, in the order token, then
  `manage_own_conversations`, then canonical IDs, then the body. The owner is
  always `caller.reader.user_id`.
- Ownership, idempotency, locking, and audit: `rate_answer`, `remove_rating`,
  and `_owned_answer` in `persistence/conversations.py`.
- The transaction: `DatabaseAnswerFeedback` (`answering/feedback_store.py`),
  one transaction per call.
- Retries: the client. A repeated PUT is safe because the upsert's `WHERE`
  makes it a no-op; the service retries nothing.

## Expected failure

Without the ownership check, the only earlier writer, `rate_message`, accepts
any existing Message ID: bob could rate alice's Answer, and the foreign-key
error for a made-up ID would tell him which IDs are real. Without the upsert's
`WHERE`, a double click moves `rated_at` and writes a second audit row.
Without `FOR SHARE`, a rating could commit as `allowed` after a concurrent
deletion committed.

## What changed

| File | Change |
|---|---|
| `src/knowledge_service/audit.py` | `AuditAction.MESSAGE_RATING_REMOVED = "message.rating_removed"` |
| `src/knowledge_service/persistence/schema.py` | The new action in `ck_audit_events_action` |
| `migrations/versions/c5d6e7f8a9b0_rating_removal.py` | New: replaces the constraint; the downgrade refuses once a removal is recorded |
| `src/knowledge_service/persistence/conversations.py` | `rate_answer`, `remove_rating`, `_owned_answer`, `_record_rating_event`, `_request`; module docstring |
| `src/knowledge_service/answering/feedback_store.py` | New: `DatabaseAnswerFeedback` |
| `src/knowledge_service/contracts.py` | `RatingRequest` (strict, `up`/`down` only), `AnswerRating` |
| `src/knowledge_service/app.py` | `AnswerFeedback` port, `feedback=` parameter, `PUT` and `DELETE /v1/conversations/{conversation_id}/messages/{message_id}/feedback`, `_feedback_unavailable`, `_answer_not_found` |
| `src/knowledge_service/api_routes.py` | Both feedback routes `_SERVED` |
| `src/knowledge_service/service.py` | `feedback=DatabaseAnswerFeedback(runtime)` |
| `tests/test_api_routes.py`, `tests/test_app_authentication.py` | Error statuses, the `Rating` fake, PUT bodies in the before-the-role test, `{message_id}` in the role matrix |
| `tests/test_answer_feedback_integration.py` | New: 20 HTTP tests against PostgreSQL |
| `docs/architecture.md`, `docs/threat-model.md` | The routes, the `message_feedback` constraint, the eighth audit action, the entry-point row, the known gaps |

## Behaviour proved over HTTP and PostgreSQL

| Case | Result |
|---|---|
| alice rates her Answer `up` | 200 `{message_id, rating: "up", rated_at}`; one row; one `message.rated` `allowed` event with `{"rating": "up"}` and the request's ID |
| The same rating 5 minutes later | 200, the first body unchanged (old `rated_at`); still one row, one event |
| Changed to `down` | 200 with the new time; events `[{"rating": "up"}, {"rating": "down"}]` |
| DELETE, then DELETE again | 204, 204; no row; one `message.rating_removed` event with `{"rating": "down"}` |
| bob rates alice's Answer, a made-up ID, and removes alice's rating | 404 `answer_not_found`, byte-identical apart from `date`; alice's rating unchanged; three `denied` events, actor bob, empty metadata |
| Abstained or failed reply; alice's Question; an Answer under another Conversation | 404; no row |
| Malformed IDs or body (not a UUID, braced UUID, `meh`, extra field, `true`, `{}`) | 422; no audit event, so no SQL ran |
| A `content-manager` without the `user` role | 403; no row, no event |
| Deleted Conversation | PUT and DELETE 404; purging its rows cascades the rating |
| At the retention deadline | 404 |
| `GET` on the feedback URL | 405: no route reads ratings back; no Message text in audit rows; `evaluation_runs` empty and `jobs` unchanged |
| Two identical PUTs at once | both 200; one row; one event |
| A rating while a deletion holds the Conversation's row | still waiting after 0.3 s; after the deletion commits it returns `None`; no row |

## Deliberate breaks

Each line removed from `conversations.py` in turn, with
`PYTHONDONTWRITEBYTECODE=1`, then restored:

| Removed | Failed |
|---|---|
| `where=message_feedback.c.rating != statement.excluded.rating` | 2: both "same rating" tests |
| `.with_for_update(read=True, of=conversations)` | 1: the "waits for a deletion" test |
| `messages.c.outcome == MessageOutcome.ANSWERED.value` | 2: both parameters of the "not an answer" test |
| `_live(owner_id, conversation_id, now)` | 5: ownership, Question/other Conversation, deleted, expired, waits-for-deletion |

## Gates

| Command | Result |
|---|---|
| `.venv/bin/alembic heads` | `c5d6e7f8a9b0 (head)` |
| `pytest -q tests/test_api_routes.py tests/test_app_authentication.py` | 394 passed |
| `pytest -q tests/test_answer_feedback_integration.py` (PostgreSQL) | 20 passed |
| `make format-check lint typecheck docs-check` | passed, 0 pyright errors |
| `make test-unit` | 3981 passed |
| `make test-integration` (PostgreSQL, Redis, Keycloak running) | 983 passed |
| `git diff --check` | passed |
| `pre-commit run --files` on changed files | Ruff, Pyright, unit tests passed; the file hooks skipped the three untracked files, which were checked by hand for trailing whitespace and final newlines |

All gates were run again after the review fixes below, with the same counts.

## Completion review

Two independent reviewers ran on the finished worktree, one per axis.

- **Spec:** no blocking gap. The code matches Steps 2–7, the new test file
  matches Step 8 byte for byte (before the ordering fix below), and the
  migration revises the only previous head with the exact old action list.
- **Standards:** no blocking violation. Owner from the token only; logs carry
  only the error type; one transaction per call (ADR 0012); the store sits in
  `answering` beside `conversation_store` (ADR 0013); lock order matches
  delete and purge.

Fixed during the review:

1. `docs/threat-model.md` had no entry-point row for the feedback routes and
   still said `manage_own_conversations` was "only for deleting"; both fixed.
2. The test helper `events` ordered only by `occurred_at`, which ties inside
   one test; it now orders by `(occurred_at, event_id)`, and `event_id` is a
   UUIDv7, so the order is the insertion order by construction.

Non-blocking observations, left as they are:

1. The lock-wait test proves the wait with a 0.3 s sleep, as
   `test_exclusive_sync_integration.py` does; on a very slow host it could
   pass without the rating having reached its `FOR SHARE`. Polling
   `pg_stat_activity` for a lock wait would make it exact.
2. `delete_conversation` still checks `request_id` inline instead of calling
   the new `_request` helper.
3. `CONTEXT.md` calls an Abstention "an Answer"; the code and docs say an
   abstained reply is "not an Answer" (an existing habit in
   `conversations.py`). The rule is "only an `answered` reply".
4. Untested: the migration's downgrade guard (like earlier guards), 401 and
   503 `feedback_unavailable` on these routes, IDs-before-body with an
   oversized body, DELETE on a Question or expired Conversation, and
   `denied` events for cases other than another User's.

## Security and privacy

A response holds only the caller's own rating. No route reads ratings back,
so there is no count or other User's rating to leak. Audit metadata is only
`up` or `down`, or empty for a refusal; the test plants a marker in the
Question and the Answer and finds it in no audit row. No external or paid
call is made: cost is zero.

## Replay and cancellation

A replayed PUT returns the stored rating and its original time, and writes
nothing. A request cancelled before commit rolls back the rating and its
event together (`CancelledError` is re-raised); one cancelled after commit
leaves the rating stored, and pressing the same thumb again is a no-op.

## Known limits

- No client has a Message ID yet: `/v1/questions` does not store its turns,
  and Open WebUI's thumbs stay in Open WebUI.
- A rating waits as long as another transaction holds its Conversation's row
  lock; no lock timeout is set.
- Each refused attempt writes one `denied` row, with no limit until M09-T10.
- `rate_message` and `load_message_feedback` remain unscoped, for system code
  only.

## What would falsify the design

- Product owners need counts across Users: then an aggregate read model with
  a minimum group size is needed, and the "no read route" privacy argument no
  longer holds by itself.
- A review queue built from thumbs-down Answers: it must stay a queue a
  person works through, never an automatic copy into an Evaluation Dataset.
- A burst of `denied` rows from probing outgrowing the audit table, which
  would argue for rate limits (M09-T10) or sampling refused attempts.
- A test showing a rating committed as `allowed` after its Conversation's
  deletion committed would show the lock is insufficient.

## Reflection (draft for the learner to rewrite)

1. A lost response and a retried PUT leave one row with the first
   `rated_at` and one audit event; the upsert's
   `where=message_feedback.c.rating != statement.excluded.rating` makes the
   second write a no-op, and the read-back returns the first row.
2. Cancelled after commit: the User sees an error or nothing, the rating is
   stored, and pressing the same thumb again returns 200 with the stored
   rating and no new event.
3. If "not your Answer" raised, `runtime.transaction()` would roll back and
   the `denied` audit row would vanish with it.
4. Without `FOR SHARE`: the rating reads the Conversation as live, the
   deletion commits, then the rating commits an `allowed` event. The purge
   later deletes the rating, but the audit log, which is never rewritten,
   still says it was allowed after the deletion.
5. `test_another_users_answer_reads_exactly_like_a_missing_one` fails first
   if bob can rate alice's Answer; `test_the_same_rating_again_changes_nothing`
   fails if a repeat writes a new `rated_at`.
6. See "What would falsify the design"; whatever changes, a rating must stay
   a signal reviewed by a person before any evaluation or training use.

Claude implemented all steps at the learner's request and drafted the
evidence and reflection, which the learner should rewrite in their own words.
