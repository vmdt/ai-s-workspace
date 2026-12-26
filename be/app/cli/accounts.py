from collections.abc import Sequence

from app.cli import CommandParser, non_empty, open_session
from app.core.config import load_settings
from app.services.accounts import create_account, reset_password


def user_create(argv: Sequence[str]) -> None:
    parser = CommandParser(
        'uv run python -m app.cli user-create --email an@example.com --name "An"'
    )
    parser.add_argument("--email", required=True, type=non_empty)
    parser.add_argument("--name", required=True, type=non_empty)
    args = parser.parse_args(argv)

    with open_session(load_settings().database_url) as db:
        account = create_account(db, args.email, args.name)
    print(f"Created {args.email}. Password (shown once): {account.password}")


def user_reset_password(argv: Sequence[str]) -> None:
    parser = CommandParser("uv run python -m app.cli user-reset-password --email an@example.com")
    parser.add_argument("--email", required=True, type=non_empty)
    args = parser.parse_args(argv)

    with open_session(load_settings().database_url) as db:
        password = reset_password(db, args.email)
    print(f"Reset {args.email} and ended its sessions. New password (shown once): {password}")
