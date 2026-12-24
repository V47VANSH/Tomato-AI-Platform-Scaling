"""Write down what the console's API looks like, for contracts/control-plane.openapi.json.

Run in platform/:  uv run python -m control_plane.describe_api

The console's program is checked against this file. So a field that changes here breaks its build, and not a page that
somebody is using.
"""

import json
from dataclasses import fields
from pathlib import Path
from typing import Any

from control_plane.apps import Console, create_public_app

FILE = Path(__file__).resolve().parents[5] / "contracts/control-plane.openapi.json"


def describe() -> str:
    # Nobody calls an address here, so nothing has to stand behind them.
    parts: dict[str, Any] = {field.name: None for field in fields(Console)}
    return json.dumps(create_public_app(Console(**parts)).openapi(), indent=2, ensure_ascii=False) + "\n"


if __name__ == "__main__":
    FILE.write_text(describe(), encoding="utf-8", newline="\n")
