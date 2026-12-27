from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.models import Category, Keyword
from app.db.session import Session
from app.services.categories import create_category
from app.services.names import DuplicateName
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
from tests.integration.test_keywords import error_body, sign_in_as

PATH = "/api/categories"


def counts(client: TestClient) -> tuple[dict[str, int], int]:
    """The keyword count of each category by name, and the count without one."""
    body = fetch(client, PATH)
    assert set(body) == {"items", "uncategorized_count"}
    assert all(set(item) == {"id", "name", "keyword_count"} for item in body["items"])
    by_name = {item["name"]: item["keyword_count"] for item in body["items"]}
    return by_name, body["uncategorized_count"]


def keywords_in(client: TestClient, category_id: str) -> list[tuple[str, str, datetime]]:
    body = fetch(client, f"{PATH}/{category_id}")
    assert set(body) == {"id", "name", "keywords"}
    assert body["id"] == category_id
    assert all(set(item) == {"id", "text", "created_at"} for item in body["keywords"])
    return [
        (item["id"], item["text"], datetime.fromisoformat(item["created_at"]))
        for item in body["keywords"]
    ]


def test_creating(client: TestClient, db: Session) -> None:
    sign_in_as(client, db, make_account(db))

    check_creating(client, PATH)


@pytest.mark.parametrize(("stored", "sent"), SAME_NAMES.values(), ids=SAME_NAMES.keys())
def test_the_same_name_is_refused(client: TestClient, db: Session, stored: str, sent: str) -> None:
    sign_in_as(client, db, make_account(db))

    check_the_same_name_is_refused(client, PATH, stored, sent)


def test_names_that_may_coexist(client: TestClient, db: Session) -> None:
    a = make_account(db, "a@example.test")
    b = make_account(db, "b@example.test")

    sign_in_as(client, db, a)
    for path in (PATH, "/api/tags"):
        # They differ only in their diacritics.
        create(client, path, "bán")
        create(client, path, "bàn")
        create(client, path, "Philosophy")
    sign_in_as(client, db, b)
    create(client, PATH, "Philosophy")
    create(client, "/api/tags", "Philosophy")

    assert set(counts(client)[0]) == {"Philosophy"}
    sign_in_as(client, db, a)
    assert set(counts(client)[0]) == {"bán", "bàn", "Philosophy"}
    tags = fetch(client, "/api/tags")["items"]
    assert {tag["name"] for tag in tags} == {"bán", "bàn", "Philosophy"}


def test_renaming(client: TestClient, db: Session) -> None:
    owner = make_account(db)
    sign_in_as(client, db, owner)
    category_id = create(client, PATH, "philosophy")
    put_category(client, add_keyword(db, owner), category_id)

    check_renaming(client, PATH, category_id)


@pytest.mark.parametrize(("body", "kept"), NAME_LIMITS.values(), ids=NAME_LIMITS.keys())
def test_name_limits(
    client: TestClient, db: Session, body: dict[str, object], kept: str | None
) -> None:
    sign_in_as(client, db, make_account(db))

    check_name_limits(client, db, PATH, Category, body, kept)


def test_a_keyword_appears_in_its_category(client: TestClient, db: Session) -> None:
    owner = make_account(db)
    sign_in_as(client, db, owner)
    old_at = datetime(2026, 1, 1, tzinfo=UTC)
    new_at = datetime(2026, 1, 2, tzinfo=UTC)
    old = add_keyword(db, owner, "cũ", old_at)
    new = add_keyword(db, owner, "mới", new_at)
    first = create(client, PATH, "First")
    second = create(client, PATH, "Second")
    assert counts(client) == ({"First": 0, "Second": 0}, 2)
    assert keywords_in(client, first) == []

    put_category(client, old, first)
    put_category(client, new, first)

    newest_first = [(str(new), "mới", new_at), (str(old), "cũ", old_at)]
    assert keywords_in(client, first) == newest_first
    assert counts(client) == ({"First": 2, "Second": 0}, 0)
    assert fetch(client, f"/api/keywords/{new}")["category"] == {"id": first, "name": "First"}

    put_category(client, new, second)

    assert keywords_in(client, first) == [(str(old), "cũ", old_at)]
    assert keywords_in(client, second) == [(str(new), "mới", new_at)]
    assert counts(client) == ({"First": 1, "Second": 1}, 0)
    assert fetch(client, f"/api/keywords/{new}")["category"] == {"id": second, "name": "Second"}

    put_category(client, new, None)

    assert keywords_in(client, second) == []
    assert counts(client) == ({"First": 1, "Second": 0}, 1)
    assert fetch(client, f"/api/keywords/{new}")["category"] is None


def test_deleting_a_category_keeps_its_keywords(client: TestClient, db: Session) -> None:
    owner = make_account(db)
    sign_in_as(client, db, owner)
    category_id = create(client, PATH, "Leaving")
    other_id = create(client, PATH, "Staying")
    tag_id = create(client, "/api/tags", "Exam")
    keywords = [add_keyword(db, owner, f"keyword {number}") for number in range(5)]
    for keyword_id in keywords:
        put_category(client, keyword_id, category_id)
    put_tag(client, keywords[0], tag_id)
    elsewhere = add_keyword(db, owner, "elsewhere")
    put_category(client, elsewhere, other_id)
    before = fetch(client, "/api/keywords")
    assert len(before["items"]) == 6
    assert counts(client) == ({"Leaving": 5, "Staying": 1}, 0)

    response = send(client, "DELETE", f"{PATH}/{category_id}")

    assert response.status_code == 204
    assert response.content == b""
    assert fetch(client, "/api/keywords") == before
    assert counts(client) == ({"Staying": 1}, 5)
    for keyword_id in keywords:
        assert fetch(client, f"/api/keywords/{keyword_id}")["category"] is None
    tagged = fetch(client, f"/api/keywords/{keywords[0]}")
    assert tagged["tags"] == [{"id": tag_id, "name": "Exam"}]
    stored = {row["id"]: row for row in table(db, Keyword)}
    assert [(stored[k]["category_id"], stored[k]["category_origin"]) for k in keywords] == [
        (None, None)
    ] * 5
    assert str(stored[elsewhere]["category_id"]) == other_id
    assert stored[elsewhere]["category_origin"] == "user"
    gone = client.get(f"{PATH}/{category_id}")
    assert (gone.status_code, gone.json()) == (404, error_body("NOT_FOUND"))


def test_lists_hold_only_the_users_own_items(client: TestClient, db: Session) -> None:
    a = make_account(db, "a@example.test")
    b = make_account(db, "b@example.test")

    sign_in_as(client, db, b)
    for name in ("Shared name", "Only B"):
        category_id = create(client, PATH, name)
        put_category(client, add_keyword(db, b), category_id)
        put_category(client, add_keyword(db, b), category_id)
    for _ in range(3):
        add_keyword(db, b)

    sign_in_as(client, db, a)
    add_keyword(db, a)
    # An account without categories still gets the count of its own keywords.
    assert fetch(client, PATH) == {"items": [], "uncategorized_count": 1}
    shared = create(client, PATH, "Shared name")
    put_category(client, add_keyword(db, a), shared)

    assert counts(client) == ({"Shared name": 1}, 1)
    assert len(keywords_in(client, shared)) == 1
    sign_in_as(client, db, b)
    assert counts(client) == ({"Shared name": 2, "Only B": 2}, 3)


def test_two_creations_at_once(settings: Settings, db: Session) -> None:
    owner = make_account(db)

    first, second = run_while_uncommitted(
        settings,
        lambda session: create_category(session, owner.id, "Philosophy"),
        lambda session: create_category(session, owner.id, "philosophy"),
    )

    assert first.result().name == "Philosophy"
    with pytest.raises(DuplicateName):
        second.result()
    assert [row["name"] for row in table(db, Category)] == ["Philosophy"]
