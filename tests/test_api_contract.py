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
from knowledge_service.language import Language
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
    assert answer.language is Language.ENGLISH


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
