"""Data for the frontend's browser tests. Each command prints one JSON object."""

import json
import os
import sys
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from alembic.util import CommandError as MigrationError
from sqlalchemy import func, insert, select, text, update

from app.cli import Command, CommandError, CommandParser, non_empty, open_session, run
from app.db.models import Base, Keyword, User, UserSession
from app.db.session import Session
from app.services.accounts import create_account, normalize_email
from app.services.sessions import SESSION_LIFETIME
from tests.support.database import check_database, prepare_database

PROGRAM = "uv run python -m tests.support.e2e"
E2E_DATABASE = frozenset({"ai_study_e2e"})
NEWEST_KEYWORD = datetime(2026, 1, 20, 5, tzinfo=UTC)


def _database_url() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise CommandError("DATABASE_URL is not set.")
    try:
        return check_database(url, E2E_DATABASE).render_as_string(hide_password=False)
    except ValueError as error:
        raise CommandError(str(error)) from None


def _restore_keywords(db: Session) -> None:
    db.execute(text("alter table if exists keyword_offline rename to keyword"))


def prepare(argv: Sequence[str]) -> None:
    CommandParser(f"{PROGRAM} prepare").parse_args(argv)
    url = _database_url()
    try:
        prepare_database(url)
    except MigrationError as error:
        raise CommandError(str(error)) from None
    tables = ", ".join(f'"{name}"' for name in Base.metadata.tables)
    with open_session(url) as db:
        # An interrupted run can leave the table renamed.
        _restore_keywords(db)
        db.execute(text(f"truncate {tables}"))
        db.commit()
    print(json.dumps({}))


def create_user(argv: Sequence[str]) -> None:
    parser = CommandParser(f"{PROGRAM} create-user [--keyword TEXT]...")
    parser.add_argument("--keyword", action="append", default=[], type=non_empty)
    args = parser.parse_args(argv)

    email = f"{uuid.uuid4()}@example.test"
    keywords = [{"id": uuid.uuid4(), "text": keyword} for keyword in args.keyword]
    with open_session(_database_url()) as db:
        account = create_account(db, email, "Test")
        if keywords:
            db.execute(
                insert(Keyword),
                [
                    {
                        **keyword,
                        "user_id": account.user_id,
                        "created_at": NEWEST_KEYWORD - timedelta(days=index),
                    }
                    for index, keyword in enumerate(keywords)
                ],
            )
            db.commit()
    created = {"email": email, "password": account.password, "keywords": keywords}
    print(json.dumps(created, default=str))


def age_session(argv: Sequence[str]) -> None:
    parser = CommandParser(f"{PROGRAM} age-session --email E --days N")
    parser.add_argument("--email", required=True, type=non_empty)
    parser.add_argument("--days", required=True, type=int)
    args = parser.parse_args(argv)

    renewed_at = func.now() - timedelta(days=args.days)
    with open_session(_database_url()) as db:
        user_id = select(User.id).where(User.email == normalize_email(args.email))
        aged = db.execute(
            update(UserSession)
            .where(UserSession.user_id == user_id.scalar_subquery())
            .values(renewed_at=renewed_at, expires_at=renewed_at + SESSION_LIFETIME)
            .returning(UserSession.id),
            execution_options={"synchronize_session": False},
        ).all()
        db.commit()
    if not aged:
        raise CommandError("This account has no sessions.")
    print(json.dumps({"sessions": len(aged)}))


def break_keywords(argv: Sequence[str]) -> None:
    CommandParser(f"{PROGRAM} break-keywords").parse_args(argv)
    with open_session(_database_url()) as db:
        db.execute(text("alter table keyword rename to keyword_offline"))
        db.commit()
    print(json.dumps({}))


def restore_keywords(argv: Sequence[str]) -> None:
    CommandParser(f"{PROGRAM} restore-keywords").parse_args(argv)
    with open_session(_database_url()) as db:
        _restore_keywords(db)
        db.commit()
    print(json.dumps({}))


COMMANDS: dict[str, Command] = {
    "prepare": prepare,
    "create-user": create_user,
    "age-session": age_session,
    "break-keywords": break_keywords,
    "restore-keywords": restore_keywords,
}


def main(argv: Sequence[str]) -> int:
    return run(f"{PROGRAM} {' | '.join(COMMANDS)}", COMMANDS, argv)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
