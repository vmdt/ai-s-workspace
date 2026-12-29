"""What the category, tag and keyword label tests share."""

import json
import threading
import time
import uuid
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import UTC, datetime
from typing import Any

from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import Engine, event, select, text

from app.core.config import Settings
from app.db.models import Base, Category, Keyword, KeywordTag, Tag
from app.db.session import Session, make_engine
from tests.conftest import APP_URL, Account
from tests.integration.test_keywords import error_body

CREATED_AT = datetime(2026, 1, 1, tzinfo=UTC)
TIMEOUT = 10.0

# (stored, sent): two spellings of one name. The escapes keep composed and decomposed apart.
COMPOSED = "Tri\u1ebft h\u1ecdc"
DECOMPOSED = "Trie\u0302\u0301t ho\u0323c"
SAME_NAMES = {
    "lower case": ("Philosophy", "philosophy"),
    "upper case with spaces": ("Philosophy", " PHILOSOPHY "),
    "doubled inner space": ("học máy", "Học  máy"),
    "composed then decomposed": (COMPOSED, DECOMPOSED),
    "decomposed then composed": (DECOMPOSED, COMPOSED),
}

# (body, the stored name), where None means that the body is refused.
NAME_LIMITS: dict[str, tuple[dict[str, object], str | None]] = {
    "50 letters": ({"name": "a" * 50}, "a" * 50),
    "50 emoji": ({"name": "😀" * 50}, "😀" * 50),
    "50 letters with spaces around": ({"name": "  " + "a" * 50 + "  "}, "a" * 50),
    "inner spaces": ({"name": "a  b"}, "a  b"),
    "empty": ({"name": ""}, None),
    "spaces": ({"name": "   "}, None),
    "51 letters": ({"name": "a" * 51}, None),
    "nul": ({"name": "a\u0000b"}, None),
    "lone surrogate": ({"name": "a\ud800b"}, None),
    "null": ({"name": None}, None),
    "number": ({"name": 1}, None),
    "missing": ({}, None),
}


def send(
    client: TestClient, method: str, path: str, body: object = None, origin: str = APP_URL
) -> Response:
    headers = {"Origin": origin}
    content = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        # json.dumps writes non-ASCII characters as escapes, so even a lone surrogate can be sent.
        content = json.dumps(body)
    response: Response = client.request(method, path, content=content, headers=headers)
    return response


def create(client: TestClient, path: str, name: str) -> str:
    """Create a category or tag and return its ID."""
    response = send(client, "POST", path, {"name": name})
    assert response.status_code == 201
    return str(response.json()["id"])


def fetch(client: TestClient, path: str) -> dict[str, Any]:
    response = client.get(path)
    assert response.status_code == 200
    body: dict[str, Any] = response.json()
    return body


def put_category(client: TestClient, keyword_id: object, category_id: str | None) -> None:
    path = f"/api/keywords/{keyword_id}/category"
    assert send(client, "PUT", path, {"category_id": category_id}).status_code == 204


def put_tag(client: TestClient, keyword_id: object, tag_id: str) -> None:
    assert send(client, "PUT", f"/api/keywords/{keyword_id}/tags/{tag_id}").status_code == 204


def add_keyword(
    db: Session, owner: Account, text: str = "osmosis", created_at: datetime = CREATED_AT
) -> uuid.UUID:
    keyword_id = uuid.uuid4()
    db.add(Keyword(id=keyword_id, user_id=owner.id, text=text, created_at=created_at))
    db.commit()
    return keyword_id


def table(db: Session, model: type[Base]) -> list[dict[str, Any]]:
    rows = db.execute(select(model.__table__)).mappings().all()
    db.commit()
    return sorted((dict(row) for row in rows), key=repr)


def snapshot(db: Session) -> list[list[dict[str, Any]]]:
    """Every row that a category or tag endpoint could change."""
    return [table(db, model) for model in (Category, Tag, Keyword, KeywordTag)]


def check_creating(client: TestClient, path: str) -> None:
    response = send(client, "POST", path, {"name": "  Philosophy "})

    assert response.status_code == 201
    body = response.json()
    assert set(body) == {"id", "name", "keyword_count"}
    assert (body["name"], body["keyword_count"]) == ("Philosophy", 0)
    assert uuid.UUID(body["id"])
    assert fetch(client, path)["items"] == [body]


def check_the_same_name_is_refused(client: TestClient, path: str, stored: str, sent: str) -> None:
    first = create(client, path, stored)

    again = send(client, "POST", path, {"name": sent})

    assert again.status_code == 409
    assert again.json() == error_body("DUPLICATE", "name")
    kept = [(item["id"], item["name"]) for item in fetch(client, path)["items"]]
    assert kept == [(first, stored)]

    other = create(client, path, "Other")

    renamed = send(client, "PATCH", f"{path}/{other}", {"name": sent})

    assert renamed.status_code == 409
    assert renamed.json() == error_body("DUPLICATE", "name")
    names = {item["id"]: item["name"] for item in fetch(client, path)["items"]}
    assert names == {first: stored, other: "Other"}


def check_renaming(client: TestClient, path: str, item_id: str) -> None:
    """Expect an item called "philosophy" with exactly one keyword."""
    for name in ("Philosophy", "Logic"):
        response = send(client, "PATCH", f"{path}/{item_id}", {"name": f"  {name} "})

        expected = {"id": item_id, "name": name, "keyword_count": 1}
        assert response.status_code == 200
        assert response.json() == expected
        assert fetch(client, path)["items"] == [expected]


def check_name_limits(
    client: TestClient,
    db: Session,
    path: str,
    model: type[Category] | type[Tag],
    body: dict[str, object],
    kept: str | None,
) -> None:
    created = send(client, "POST", path, body)

    if kept is not None:
        assert created.status_code == 201
        assert created.json()["name"] == kept
        assert [row["name"] for row in table(db, model)] == [kept]
        return
    assert created.status_code == 422
    assert created.json() == error_body("INVALID_INPUT", "name")
    assert table(db, model) == []

    item_id = create(client, path, "Philosophy")

    renamed = send(client, "PATCH", f"{path}/{item_id}", body)

    assert renamed.status_code == 422
    assert renamed.json() == error_body("INVALID_INPUT", "name")
    assert [row["name"] for row in table(db, model)] == ["Philosophy"]


def _waits_for_a_lock(engine: Engine) -> bool:
    with engine.connect() as connection:
        waiting = connection.scalar(
            text(
                "select count(*) from pg_stat_activity"
                " where datname = current_database() and wait_event_type = 'Lock'"
            )
        )
    return bool(waiting)


def _wait_until(condition: Callable[[], bool]) -> None:
    deadline = time.monotonic() + TIMEOUT
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.01)


def run_while_uncommitted[First, Second](
    settings: Settings, first: Callable[[Session], First], second: Callable[[Session], Second]
) -> tuple[Future[First], Future[Second]]:
    """Run two calls, each in its own thread and session, so that they really overlap.

    The first call stops just before its commit. The second then starts and has to wait for a lock
    of the first, after which the first commits. Both calls are over when this returns.
    """
    engine = make_engine(settings.database_url)
    held = threading.Event()
    release = threading.Event()

    def hold(session: object) -> None:
        held.set()
        assert release.wait(TIMEOUT), "never released"

    try:
        with Session(engine) as one, Session(engine) as two, ThreadPoolExecutor(2) as pool:
            event.listen(one, "before_commit", hold)
            try:
                leader = pool.submit(first, one)
                _wait_until(lambda: held.is_set() or leader.done())
                assert held.is_set(), "the first call never reached its commit"
                follower = pool.submit(second, two)
                _wait_until(lambda: follower.done() or _waits_for_a_lock(engine))
                assert not follower.done(), "the second call did not wait for the first"
            finally:
                release.set()
            leader.exception(TIMEOUT)
            follower.exception(TIMEOUT)
    finally:
        engine.dispose()
    return leader, follower
