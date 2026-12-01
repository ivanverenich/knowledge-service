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
