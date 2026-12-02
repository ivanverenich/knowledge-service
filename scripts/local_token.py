"""Print a local Keycloak access token for one demo user, to try the API.

    TOKEN="$(uv run python scripts/local_token.py bob)"

It logs in the way Open WebUI does, with the user's password from the
Git-ignored deploy/keycloak/.env, and prints only the access token. The
token lasts five minutes. For local development only.
"""

import asyncio
import sys
from pathlib import Path

import httpx

# The login helper the integration tests use; tests/ is not a package.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from keycloak_flow import SECRETS, LoginRefused, local_secrets, log_in

PASSWORDS = {
    "alice": "KS_ALICE_PASSWORD",
    "bob": "KS_BOB_PASSWORD",
    "carol": "KS_CAROL_PASSWORD",
}


class MissingSecret(Exception):
    """deploy/keycloak/.env has no value of this name."""


async def access_token(username: str) -> str:
    secrets = local_secrets(SECRETS)
    for name in (PASSWORDS[username], "KS_OPEN_WEBUI_CLIENT_SECRET"):
        if name not in secrets:
            raise MissingSecret(name)
    async with httpx.AsyncClient(timeout=10) as client:
        tokens = await log_in(
            client,
            username,
            secrets[PASSWORDS[username]],
            client_secret=secrets["KS_OPEN_WEBUI_CLIENT_SECRET"],
        )
    return tokens.access_token


def main(arguments: list[str]) -> int:
    if len(arguments) != 1 or arguments[0] not in PASSWORDS:
        sys.stderr.write("usage: local_token.py alice|bob|carol\n")
        return 2
    if not SECRETS.exists():
        sys.stderr.write("no deploy/keycloak/.env: run make keycloak-up first\n")
        return 1
    try:
        token = asyncio.run(access_token(arguments[0]))
    except MissingSecret as missing:
        sys.stderr.write(
            f"deploy/keycloak/.env has no {missing}: run make keycloak-reset\n"
        )
        return 1
    except (httpx.HTTPError, LoginRefused) as error:
        sys.stderr.write(f"login failed: {type(error).__name__}: {error}\n")
        return 1
    sys.stdout.write(f"{token}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
