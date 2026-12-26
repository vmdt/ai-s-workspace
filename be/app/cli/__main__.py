import sys
from collections.abc import Sequence

from app.cli import Command, run
from app.cli.accounts import user_create, user_reset_password
from app.cli.openapi import export_openapi
from app.cli.seed import seed

COMMANDS: dict[str, Command] = {
    "user-create": user_create,
    "user-reset-password": user_reset_password,
    "seed": seed,
    "export-openapi": export_openapi,
}


def main(argv: Sequence[str]) -> int:
    return run(f"uv run python -m app.cli {' | '.join(COMMANDS)}", COMMANDS, argv)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
