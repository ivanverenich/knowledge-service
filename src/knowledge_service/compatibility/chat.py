"""Chat completions of the OpenAI-compatible adapter: one Question, one Answer.

An OpenAI client sends `POST {base}/chat/completions` with the model it
chose and the whole chat so far as `messages`. This module turns that
request into one native `Question`, and the native Answer back into
OpenAI's `chat.completion`. The native workflow decides everything else:
which Evidence the caller may read, whether to answer or abstain, and the
audit record.

What the translation promises:

- **Only what it can honour.** A request names the configured model and
  sends `messages`, and at most `stream`, `stream_options` with
  `include_usage`, and `n: 1` besides. Any other parameter, such as
  `temperature`, `max_tokens`, or `tools`, is refused with
  `unsupported_parameter` and its name, never ignored: the native
  workflow has fixed generation settings and a fixed answer format.
- **Only user and assistant messages.** A `system` or `developer` message
  would ask to replace the service's own instructions, and a `tool`
  message answers a tool this service never offers; both are refused.
- **The newest user message is the Question.** The chat must end with a
  user message of 1 to 4,000 visible characters. Earlier messages are
  checked for shape and size and then dropped: the client wrote them, so
  an "assistant" message may say anything, and the native workflow has no
  History input yet. Each request is answered as a standalone Question.
- **Bounded.** At most `MAX_CHAT_MESSAGES` messages of at most
  `MAX_CHAT_MESSAGE_CHARACTERS` each, inside a body of `MAX_CHAT_BODY_BYTES`.
- **Quiet.** A refusal has a fixed message and names a parameter, never a
  value the client sent.
"""

import re
from typing import Final, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from knowledge_service.answering.events import StreamedAnswer, StreamOutcome
from knowledge_service.answering.prompt import has_visible_text
from knowledge_service.compatibility.citations import with_sources
from knowledge_service.compatibility.models import CompatibleModel
from knowledge_service.contracts import Question
from knowledge_service.conversations import ConversationLimits, InvalidConversation
from knowledge_service.language import Language

# The bounds of a stored Conversation (`ConversationLimits`), so a chat a
# client may send fits what the service could later keep.
MAX_CHAT_MESSAGES: Final = ConversationLimits().max_messages
MAX_CHAT_MESSAGE_CHARACTERS: Final = ConversationLimits().max_message_characters
# One request's body: room for a long chat, small enough to hold in memory.
MAX_CHAT_BODY_BYTES: Final = 1_048_576
# A Question is 1 to 4,000 characters of visible, storable text.
_QUESTION_LIMITS: Final = ConversationLimits(max_message_characters=4_000)
_ROLES: Final = frozenset({"user", "assistant"})
# A parameter name worth repeating to the client; anything else is not named.
_PARAMETER_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")


class ChatRefusal(Exception):
    """A request the adapter will not answer, as OpenAI's error tells it."""

    def __init__(
        self, status_code: int, code: str, message: str, param: str | None = None
    ) -> None:
        super().__init__(code)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.param = param


class ChatMessage(BaseModel):
    """One message of the chat, as the client sent it."""

    model_config = ConfigDict(extra="forbid", strict=True)

    role: str
    content: str = Field(max_length=MAX_CHAT_MESSAGE_CHARACTERS, repr=False)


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


def chat_request(body: bytes) -> ChatRequest:
    """The body as a `ChatRequest`, or a `ChatRefusal` naming what is wrong."""
    try:
        return ChatRequest.model_validate_json(body)
    except ValidationError as invalid:
        first = invalid.errors()[0]
        param = _param(first["loc"])
        if first["type"] == "extra_forbidden":
            raise ChatRefusal(
                400,
                "unsupported_parameter",
                "This parameter is not supported",
                param,
            ) from None
        raise ChatRefusal(
            400,
            "invalid_request",
            "The request is not a valid chat completion request",
            param,
        ) from None


def question_of(request: ChatRequest, model: CompatibleModel) -> Question:
    """The native Question a chat asks, or a `ChatRefusal`."""
    if request.model != model.model_id:
        raise ChatRefusal(404, "model_not_found", "No such model", "model")
    if request.stream_options is not None and not request.stream:
        # As OpenAI answers it: the options of a stream need a stream.
        raise ChatRefusal(
            400,
            "invalid_request",
            "Stream options are only allowed when streaming",
            "stream_options",
        )
    if request.n not in (None, 1):
        raise ChatRefusal(
            400, "unsupported_parameter", "Only one choice is supported", "n"
        )
    for index, message in enumerate(request.messages):
        if message.role not in _ROLES:
            raise ChatRefusal(
                400,
                "unsupported_message_role",
                "Only user and assistant messages are supported",
                f"messages[{index}].role",
            )
    last = len(request.messages) - 1
    if request.messages[last].role != "user":
        raise ChatRefusal(
            400,
            "invalid_request",
            "The last message must be the user's question",
            f"messages[{last}].role",
        )
    try:
        text = _QUESTION_LIMITS.checked_text(request.messages[last].content)
    except InvalidConversation:
        text = None
    # The prompt's own rule: a zero-width space or a control is not a
    # Question, and must be refused before any search runs.
    if text is None or not has_visible_text(text):
        raise ChatRefusal(
            400,
            "invalid_question",
            "The question must be 1 to 4,000 characters of visible text",
            f"messages[{last}].content",
        )
    return Question(text=text)


class AssistantMessage(BaseModel):
    """The Answer's text, or the fixed message shown instead of one."""

    role: Literal["assistant"] = "assistant"
    content: str


class ChatChoice(BaseModel):
    """The one choice: the service always gives exactly one."""

    index: Literal[0] = 0
    message: AssistantMessage
    finish_reason: Literal["stop"] = "stop"


class ChatUsage(BaseModel):
    """The tokens the provider billed; zero when no model was asked."""

    prompt_tokens: int
    completion_tokens: int
    total_tokens: int


class ChatCompletion(BaseModel):
    """OpenAI's `chat.completion` object."""

    id: str
    object: Literal["chat.completion"] = "chat.completion"
    created: int
    model: str
    choices: list[ChatChoice]
    usage: ChatUsage


def chat_completion(
    answer: StreamedAnswer,
    *,
    model: CompatibleModel,
    created: int,
    language: Language,
) -> ChatCompletion:
    """The completion for an Answer that was answered or abstained.

    An Answer keeps its text and lists its sources; an abstention shows its
    fixed message, as a native client shows it. A failed Answer has no
    completion: the route answers it with an error.
    """
    content = reply_content(answer, language)
    return ChatCompletion(
        id=completion_id(answer.request_id),
        created=created,
        model=model.model_id,
        choices=[ChatChoice(message=AssistantMessage(content=content))],
        usage=chat_usage(answer),
    )


def completion_id(request_id: UUID) -> str:
    """The completion's ID: the request's, so logs and replies match."""
    return f"chatcmpl-{request_id.hex}"


def reply_content(answer: StreamedAnswer, language: Language) -> str:
    """What the client shows: the Answer with its sources, or the abstention."""
    if answer.outcome is StreamOutcome.ANSWERED:
        return with_sources(answer.text, answer.citations, language)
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


def _param(location: tuple[int | str, ...]) -> str | None:
    """`n` or `messages[2].content` for an error's location, or None.

    Pydantic may add the name of a type to a location, as in `stream.bool`;
    only the parameter and, inside `messages`, the message and its field
    are named. A name that is not a plain identifier is not repeated.
    """
    if not location or type(location[0]) is not str:
        return None
    name = location[0]
    if name != "messages" or len(location) < 2 or type(location[1]) is not int:
        return name if _PARAMETER_NAME.fullmatch(name) else None
    param = f"messages[{location[1]}]"
    if len(location) > 2:
        field_name = location[2]
        if type(field_name) is not str or not _PARAMETER_NAME.fullmatch(field_name):
            return None
        param += f".{field_name}"
    return param
