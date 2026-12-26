from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, insert, make_url

from app.cli import CommandError, CommandParser, open_session
from app.core.config import load_settings
from app.db.models import Keyword, User
from app.services.accounts import create_account

LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")

# Each sample is an email, a name and its keywords, newest first.
SAMPLES = (
    (
        "an@example.test",
        "An",
        ("Spaced repetition", "Machine Learning", "Quang hợp", "Lạm phát"),
    ),
    (
        "binh@example.test",
        "Bình",
        ("Zettelkasten", "Opportunity cost", "Collocation", "Học máy"),
    ),
)


def require_local(database_url: str) -> None:
    url = make_url(database_url)
    # These query parameters override the host in the address.
    for name in ("host", "hostaddr", "service"):
        if name in url.query:
            value = url.query[name]
            host = value if isinstance(value, str) else ",".join(value)
            break
    else:
        host = url.host or ""
        if host in LOCAL_HOSTS:
            return
    raise CommandError(f'Sample data is only for a local database, not "{host}".')


def seed(argv: Sequence[str]) -> None:
    CommandParser("uv run python -m app.cli seed").parse_args(argv)
    database_url = load_settings().database_url
    require_local(database_url)

    with open_session(database_url) as db:
        db.execute(delete(User).where(User.email.in_([email for email, _, _ in SAMPLES])))
        db.commit()
        for email, name, keywords in SAMPLES:
            account = create_account(db, email, name)
            now = datetime.now(UTC)
            db.execute(
                insert(Keyword),
                [
                    {
                        "user_id": account.user_id,
                        "text": text,
                        "created_at": now - timedelta(days=index),
                    }
                    for index, text in enumerate(keywords)
                ],
            )
            db.commit()
            print(f"{email}  {account.password}")
