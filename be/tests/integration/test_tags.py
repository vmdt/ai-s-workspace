import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.models import KeywordTag, Tag
from app.db.session import Session
from app.services.names import DuplicateName
from app.services.tags import create_tag
from tests.conftest import make_account
from tests.integration.label_support import (
    NAME_LIMITS,
    SAME_NAMES,
    add_keyword,
    check_creating,
    check_name_limits,
    check_renaming,
    check_the_same_name_is_refused,
    create,
    fetch,
    put_category,
    put_tag,
    run_while_uncommitted,
    send,
    table,
)
from tests.integration.test_keywords import sign_in_as

PATH = "/api/tags"


def counts(client: TestClient) -> dict[str, int]:
    """The keyword count of each tag by name."""
    body = fetch(client, PATH)
    assert set(body) == {"items"}
    assert all(set(item) == {"id", "name", "keyword_count"} for item in body["items"])
    return {item["name"]: item["keyword_count"] for item in body["items"]}


def test_creating(client: TestClient, db: Session) -> None:
    sign_in_as(client, db, make_account(db))

    check_creating(client, PATH)


@pytest.mark.parametrize(("stored", "sent"), SAME_NAMES.values(), ids=SAME_NAMES.keys())
def test_the_same_name_is_refused(client: TestClient, db: Session, stored: str, sent: str) -> None:
    sign_in_as(client, db, make_account(db))

    check_the_same_name_is_refused(client, PATH, stored, sent)


def test_renaming(client: TestClient, db: Session) -> None:
    owner = make_account(db)
    sign_in_as(client, db, owner)
    tag_id = create(client, PATH, "philosophy")
    put_tag(client, add_keyword(db, owner), tag_id)

    check_renaming(client, PATH, tag_id)


@pytest.mark.parametrize(("body", "kept"), NAME_LIMITS.values(), ids=NAME_LIMITS.keys())
def test_name_limits(
    client: TestClient, db: Session, body: dict[str, object], kept: str | None
) -> None:
    sign_in_as(client, db, make_account(db))

    check_name_limits(client, db, PATH, Tag, body, kept)


def test_deleting_a_tag_keeps_its_keywords(client: TestClient, db: Session) -> None:
    owner = make_account(db)
    sign_in_as(client, db, owner)
    category_id = create(client, "/api/categories", "Science")
    leaving = create(client, PATH, "Leaving")
    staying = create(client, PATH, "Staying")
    first = add_keyword(db, owner, "first")
    second = add_keyword(db, owner, "second")
    put_category(client, first, category_id)
    put_tag(client, first, leaving)
    put_tag(client, first, staying)
    put_tag(client, second, leaving)
    before = fetch(client, "/api/keywords")
    assert counts(client) == {"Leaving": 2, "Staying": 1}

    response = send(client, "DELETE", f"{PATH}/{leaving}")

    assert response.status_code == 204
    assert response.content == b""
    assert fetch(client, "/api/keywords") == before
    assert counts(client) == {"Staying": 1}
    one = fetch(client, f"/api/keywords/{first}")
    assert one["tags"] == [{"id": staying, "name": "Staying"}]
    assert one["category"] == {"id": category_id, "name": "Science"}
    assert fetch(client, f"/api/keywords/{second}")["tags"] == []
    assert [str(row["tag_id"]) for row in table(db, KeywordTag)] == [staying]


def test_lists_hold_only_the_users_own_items(client: TestClient, db: Session) -> None:
    a = make_account(db, "a@example.test")
    b = make_account(db, "b@example.test")

    sign_in_as(client, db, b)
    for name in ("Shared name", "Only B"):
        tag_id = create(client, PATH, name)
        put_tag(client, add_keyword(db, b), tag_id)
        put_tag(client, add_keyword(db, b), tag_id)

    sign_in_as(client, db, a)
    assert fetch(client, PATH) == {"items": []}
    put_tag(client, add_keyword(db, a), create(client, PATH, "Shared name"))

    assert counts(client) == {"Shared name": 1}
    sign_in_as(client, db, b)
    assert counts(client) == {"Shared name": 2, "Only B": 2}


def test_two_creations_at_once(settings: Settings, db: Session) -> None:
    owner = make_account(db)

    first, second = run_while_uncommitted(
        settings,
        lambda session: create_tag(session, owner.id, "Philosophy"),
        lambda session: create_tag(session, owner.id, "philosophy"),
    )

    assert first.result().name == "Philosophy"
    with pytest.raises(DuplicateName):
        second.result()
    assert [row["name"] for row in table(db, Tag)] == ["Philosophy"]
