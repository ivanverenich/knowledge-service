"""Create the local Open WebUI's secret once, in a file Git ignores.

`make open-webui-up` runs this before starting Open WebUI. It writes
`deploy/open-webui/.env` with a random `WEBUI_SECRET_KEY`, readable by the
owner only, and prints the file's name but never the value. The key signs
Open WebUI's sessions and encrypts the Keycloak tokens it stores, so an
existing file is kept: a new key would sign everyone out and make the
stored tokens unreadable. `make open-webui-reset` starts over.
"""

import os
import secrets
import sys
from pathlib import Path

DEFAULT_PATH = Path(__file__).resolve().parents[1] / "deploy/open-webui/.env"
NAME = "WEBUI_SECRET_KEY"


def main(argv: list[str]) -> int:
    path = Path(argv[1]) if len(argv) > 1 else DEFAULT_PATH
    if path.exists():
        lines = path.read_text(encoding="utf-8").splitlines()
        values = [
            line.split("=", 1)[1] for line in lines if line.startswith(f"{NAME}=")
        ]
        if not values or not values[0].strip():
            sys.stderr.write(
                f"{path.name} lacks {NAME}; run `make open-webui-reset` to start over\n"
            )
            return 1
        # A copy or an editor may have left it readable by others.
        path.chmod(0o600)
        sys.stdout.write(f"kept the existing {path.name}\n")
        return 0
    try:
        # O_EXCL: never replace or follow a file that is already there,
        # such as one another run created meanwhile, or a broken symlink.
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        sys.stderr.write(f"{path.name} is in the way; remove it, then run this again\n")
        return 1
    with os.fdopen(descriptor, "w", encoding="utf-8") as file:
        file.write("# Local Open WebUI secret; generated, never commit.\n")
        file.write(f"{NAME}={secrets.token_urlsafe(32)}\n")
    sys.stdout.write(f"created {path.name} with 1 secret\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
