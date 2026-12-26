import json
from collections.abc import Sequence
from pathlib import Path

from fastapi import FastAPI

from app.cli import CommandError, CommandParser
from app.core.config import Settings
from app.main import create_app

OPENAPI_FILE = Path(__file__).resolve().parents[2] / "openapi.json"


def write_schema(app: FastAPI, path: Path, *, check: bool = False) -> None:
    """Write the app's schema to `path`. With `check`, only compare, and raise if stale."""
    content = f"{json.dumps(app.openapi(), indent=2, ensure_ascii=False)}\n".encode()
    if not check:
        path.write_bytes(content)
    elif not path.is_file() or path.read_bytes() != content:
        raise CommandError("be/openapi.json is out of date. Run make api-types.")


def export_openapi(argv: Sequence[str]) -> None:
    parser = CommandParser("uv run python -m app.cli export-openapi [--check]")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)

    # The schema does not depend on the settings, and creating the app does not connect.
    settings = Settings(
        database_url="postgres://localhost/placeholder",
        app_url="http://localhost",
        _env_file=None,
    )
    write_schema(create_app(settings), OPENAPI_FILE, check=args.check)
