"""The native API's published contract: its OpenAPI document as a file.

`openapi_text` is the app's OpenAPI document in one fixed spelling, so the
same app always gives the same bytes. `scripts/export_openapi.py` writes it
to `OPENAPI_FILE`, and a test fails while the committed file differs.
"""

import json
from pathlib import Path
from typing import Final

from knowledge_service.app import create_app

# Relative to the repository root.
OPENAPI_FILE: Final = Path("docs/api/openapi.json")


def openapi_text() -> str:
    """The OpenAPI document as committed: sorted keys, two-space indent."""
    document = create_app().openapi()
    return json.dumps(document, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
