"""Write the native API's OpenAPI document to docs/api/openapi.json."""

import sys
from pathlib import Path

from knowledge_service.api_contract import OPENAPI_FILE, openapi_text


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    target = root / OPENAPI_FILE
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(openapi_text(), encoding="utf-8")
    sys.stdout.write(f"wrote {OPENAPI_FILE}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
