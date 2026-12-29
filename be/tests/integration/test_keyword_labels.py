"""Assigning categories and tags, and the rules that hold across all their endpoints."""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response

from app.core.config import Settings
from app.db.models import Category, Keyword, KeywordTag, Tag
from app.db.session import Session
from app.services.categories import (
    create_category,
    delete_category,
    get_category,
    list_categories,
    rename_category,
)
from app.services.keyword_labels import add_tag, remove_tag, set_category
from app.services.keywords import get_keyword
from app.services.names import DuplicateName, InvalidName
from app.services.tags import create_tag, delete_tag, list_tags, rename_tag
from tests.conftest import APP_URL, Account, make_account
from tests.integration.label_support import (
    add_keyword,
    put_category,
    put_tag,
    run_while_uncommitted,
    send,
    snapshot,
    table,
)
from tests.integration.test_keywords import error_body, sign_in_as


@dataclass(frozen=True)
class Owned:
    """A keyword in a category and with a tag, and one tag that it does not have."""

    account: Account
    keyword: uuid.UUID
    category: uuid.UUID
    tag: uuid.UUID
    other_tag: uuid.UUID

    def ids(self) -> dict[str, str]:
        return {
            "keyword": str(self.keyword),
            "category": str(self.category),
            "tag": str(self.tag),
            "other_tag": str(self.other_tag),
        }


def make_owned(db: Session, email: str) -> Owned:
    account = make_account(db, email)
    owned = Owned(account, uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4())
    db.add(
        Category(id=owned.category, user_id=account.id, name="Science", normalized_name="science")
    )
    db.add(Tag(id=owned.tag, user_id=account.id, name="Exam", normalized_name="exam"))
    db.add(Tag(id=owned.other_tag, user_id=account.id, name="Later", normalized_name="later"))
    db.flush()
    db.add(
        Keyword(
            id=owned.keyword,
            user_id=account.id,
            text="osmosis",
            category_id=owned.category,
            category_origin="user",
        )
    )
    db.flush()
    db.add(
        KeywordTag(user_id=account.id, keyword_id=owned.keyword, tag_id=owned.tag, origin="user")
    )
    db.commit()
    return owned


def fill(template: object, ids: dict[str, str]) -> Any:
    """Put the IDs into a path or a body."""
    if isinstance(template, str):
        return template.format(**ids)
    if isinstance(template, dict):
        return {key: fill(value, ids) for key, value in template.items()}
    return template


def call(
    client: TestClient,
    method: str,
    path: str,
    body: object,
    ids: dict[str, str],
    origin: str = APP_URL,
) -> Response:
    return send(client, method, fill(path, ids), fill(body, ids), origin)


Endpoint = tuple[str, str, dict[str, object] | None]

# The twelve endpoints of categories, tags and assignments, each with a request that succeeds.
ENDPOINTS: dict[str, Endpoint] = {
    "list categories": ("GET", "/api/categories", None),
    "create category": ("POST", "/api/categories", {"name": "New"}),
    "read category": ("GET", "/api/categories/{category}", None),
    "rename category": ("PATCH", "/api/categories/{category}", {"name": "New"}),
    "delete category": ("DELETE", "/api/categories/{category}", None),
    "list tags": ("GET", "/api/tags", None),
    "create tag": ("POST", "/api/tags", {"name": "New"}),
    "rename tag": ("PATCH", "/api/tags/{tag}", {"name": "New"}),
    "delete tag": ("DELETE", "/api/tags/{tag}", None),
    "set category": ("PUT", "/api/keywords/{keyword}/category", {"category_id": None}),
    "add tag": ("PUT", "/api/keywords/{keyword}/tags/{other_tag}", None),
    "remove tag": ("DELETE", "/api/keywords/{keyword}/tags/{tag}", None),
}
CHANGING = {name: endpoint for name, endpoint in ENDPOINTS.items() if endpoint[0] != "GET"}


@pytest.mark.parametrize("start", [None, "ai"], ids=["no choice yet", "chosen by AI"])
def test_origin_of_a_choice(client: TestClient, db: Session, start: str | None) -> None:
    owned = make_owned(db, "a@example.test")
    keyword_id = add_keyword(db, owned.account)
    db.get_one(Keyword, keyword_id).category_origin = start
    db.commit()
    sign_in_as(client, db, owned.account)

    def stored() -> tuple[uuid.UUID | None, str | None]:
        found = {row["id"]: row for row in table(db, Keyword)}[keyword_id]
        return found["category_id"], found["category_origin"]

    put_category(client, keyword_id, str(owned.category))

    assert stored() == (owned.category, "user")

    put_category(client, keyword_id, None)

    assert stored() == (None, "user")

    put_tag(client, keyword_id, str(owned.tag))

    links = [row for row in table(db, KeywordTag) if row["keyword_id"] == keyword_id]
    assert [(row["tag_id"], row["origin"]) for row in links] == [(owned.tag, "user")]


def test_choosing_no_category_first_is_a_choice(client: TestClient, db: Session) -> None:
    owner = make_account(db)
    keyword_id = add_keyword(db, owner)
    sign_in_as(client, db, owner)

    put_category(client, keyword_id, None)

    assert [row["category_origin"] for row in table(db, Keyword)] == ["user"]


def test_repeating_a_tag_request(client: TestClient, db: Session) -> None:
    owned = make_owned(db, "a@example.test")
    second = add_keyword(db, owned.account, "second")
    sign_in_as(client, db, owned.account)
    put_tag(client, second, str(owned.other_tag))
    path = f"/api/keywords/{owned.keyword}/tags/{owned.other_tag}"

    def links() -> list[tuple[str, str]]:
        return sorted((str(row["keyword_id"]), str(row["tag_id"])) for row in table(db, KeywordTag))

    kept = [(str(owned.keyword), str(owned.tag)), (str(second), str(owned.other_tag))]
    added = (str(owned.keyword), str(owned.other_tag))
    for _ in range(2):
        response = send(client, "PUT", path)

        assert (response.status_code, response.content) == (204, b"")
        assert links() == sorted([*kept, added])
    for _ in range(2):
        response = send(client, "DELETE", path)

        assert (response.status_code, response.content) == (204, b"")
        assert links() == sorted(kept)


# Each request, and which of its IDs are replaced by another account's, a missing or a bad one.
SET_CATEGORY: Endpoint = ("PUT", "/api/keywords/{keyword}/category", {"category_id": "{category}"})
ADD_TAG: Endpoint = ("PUT", "/api/keywords/{keyword}/tags/{tag}", None)
REMOVE_TAG: Endpoint = ("DELETE", "/api/keywords/{keyword}/tags/{tag}", None)
WITH_IDS: dict[str, tuple[Endpoint, tuple[str, ...]]] = {
    "read keyword": (("GET", "/api/keywords/{keyword}", None), ("keyword",)),
    "read category": (ENDPOINTS["read category"], ("category",)),
    "rename category": (ENDPOINTS["rename category"], ("category",)),
    "delete category": (ENDPOINTS["delete category"], ("category",)),
    "rename tag": (ENDPOINTS["rename tag"], ("tag",)),
    "delete tag": (ENDPOINTS["delete tag"], ("tag",)),
    "set category of keyword": (SET_CATEGORY, ("keyword",)),
    "set category to category": (SET_CATEGORY, ("category",)),
    "set category of both": (SET_CATEGORY, ("keyword", "category")),
    "clear category of keyword": (ENDPOINTS["set category"], ("keyword",)),
    "add tag to keyword": (ADD_TAG, ("keyword",)),
    "add tag of tag": (ADD_TAG, ("tag",)),
    "add tag of both": (ADD_TAG, ("keyword", "tag")),
    "remove tag from keyword": (REMOVE_TAG, ("keyword",)),
    "remove tag of tag": (REMOVE_TAG, ("tag",)),
    "remove tag of both": (REMOVE_TAG, ("keyword", "tag")),
}


@pytest.mark.parametrize(("endpoint", "replaced"), WITH_IDS.values(), ids=WITH_IDS.keys())
def test_another_accounts_items_answer_like_missing_ones(
    client: TestClient,
    db: Session,
    endpoint: Endpoint,
    replaced: tuple[str, ...],
) -> None:
    a = make_owned(db, "a@example.test")
    b = make_owned(db, "b@example.test")
    method, path, body = endpoint
    sign_in_as(client, db, a.account)
    before = snapshot(db)
    foreign_ids = {key: b.ids()[key] for key in replaced}

    def answer(ids: dict[str, str]) -> tuple[int, bytes, list[tuple[str, str]]]:
        response = call(client, method, path, body, a.ids() | ids)
        headers = [item for item in response.headers.multi_items() if item[0] != "date"]
        return response.status_code, response.content, sorted(headers)

    foreign = answer(foreign_ids)
    missing = answer({key: str(uuid.uuid4()) for key in replaced})
    malformed = answer(dict.fromkeys(replaced, "abc"))

    assert foreign == missing == malformed
    assert foreign[0] == 404
    response = call(client, method, path, body, a.ids() | foreign_ids)
    assert response.json() == error_body("NOT_FOUND")
    assert snapshot(db) == before

    # Without this, a route that finds nothing at all would pass.
    assert call(client, method, path, body, a.ids()).is_success


@pytest.mark.parametrize(("method", "path", "body"), ENDPOINTS.values(), ids=ENDPOINTS.keys())
def test_every_endpoint_needs_a_session(
    client: TestClient, db: Session, method: str, path: str, body: dict[str, object] | None
) -> None:
    assert len(ENDPOINTS) == 12
    owned = make_owned(db, "a@example.test")
    before = snapshot(db)

    response = call(client, method, path, body, owned.ids())

    assert response.status_code == 401
    assert response.json() == error_body("UNAUTHENTICATED")
    assert snapshot(db) == before

    # The same request succeeds with a session.
    sign_in_as(client, db, owned.account)
    assert call(client, method, path, body, owned.ids()).is_success


@pytest.mark.parametrize(("method", "path", "body"), CHANGING.values(), ids=CHANGING.keys())
def test_changes_need_our_origin(
    client: TestClient, db: Session, method: str, path: str, body: dict[str, object] | None
) -> None:
    assert len(CHANGING) == 9
    owned = make_owned(db, "a@example.test")
    sign_in_as(client, db, owned.account)
    before = snapshot(db)

    response = call(client, method, path, body, owned.ids(), origin="https://evil.test")

    assert response.status_code == 403
    assert response.json() == error_body("FORBIDDEN_ORIGIN")
    assert snapshot(db) == before

    # The same request from our origin changes something.
    assert call(client, method, path, body, owned.ids()).is_success
    assert snapshot(db) != before


def test_assigning_while_the_category_is_deleted(settings: Settings, db: Session) -> None:
    owner = make_account(db)
    keyword_id = str(add_keyword(db, owner))
    category_id = str(create_category(db, owner.id, "Science").id)

    deletion, assignment = run_while_uncommitted(
        settings,
        lambda session: delete_category(session, owner.id, category_id),
        lambda session: set_category(session, owner.id, keyword_id, category_id),
    )

    assert deletion.result() is True
    assert assignment.result() is False
    assert [(row["category_id"], row["category_origin"]) for row in table(db, Keyword)] == [
        (None, None)
    ]


def test_tagging_while_the_tag_is_deleted(settings: Settings, db: Session) -> None:
    owner = make_account(db)
    keyword_id = str(add_keyword(db, owner))
    tag_id = str(create_tag(db, owner.id, "Exam").id)

    deletion, tagging = run_while_uncommitted(
        settings,
        lambda session: delete_tag(session, owner.id, tag_id),
        lambda session: add_tag(session, owner.id, keyword_id, tag_id),
    )

    assert deletion.result() is True
    assert tagging.result() is False
    assert table(db, KeywordTag) == []


def test_deleting_a_category_while_it_is_assigned(settings: Settings, db: Session) -> None:
    owner = make_account(db)
    keyword_id = add_keyword(db, owner)
    category_id = str(create_category(db, owner.id, "Science").id)

    assignment, deletion = run_while_uncommitted(
        settings,
        lambda session: set_category(session, owner.id, str(keyword_id), category_id),
        lambda session: delete_category(session, owner.id, category_id),
    )

    assert assignment.result() is True
    assert deletion.result() is True
    assert table(db, Category) == []
    stored = table(db, Keyword)
    assert [(row["id"], row["category_id"], row["category_origin"]) for row in stored] == [
        (keyword_id, None, None)
    ]


def test_deleting_a_tag_while_it_is_added(settings: Settings, db: Session) -> None:
    owner = make_account(db)
    keyword_id = add_keyword(db, owner)
    tag_id = str(create_tag(db, owner.id, "Exam").id)

    tagging, deletion = run_while_uncommitted(
        settings,
        lambda session: add_tag(session, owner.id, str(keyword_id), tag_id),
        lambda session: delete_tag(session, owner.id, tag_id),
    )

    assert tagging.result() is True
    assert deletion.result() is True
    assert table(db, Tag) == []
    assert table(db, KeywordTag) == []
    assert [row["id"] for row in table(db, Keyword)] == [keyword_id]


Call = Callable[[Session, uuid.UUID, dict[str, str]], object]
MISSING = str(uuid.UUID(int=9))

# Each service call, and how it ends: "done", "not found" or the name of its refusal.
SERVICE_CALLS: dict[str, tuple[Call, str]] = {
    "list categories": (lambda db, u, i: list_categories(db, u), "done"),
    "create category": (lambda db, u, i: create_category(db, u, "New"), "done"),
    "create duplicate category": (
        lambda db, u, i: create_category(db, u, "science"),
        "DuplicateName",
    ),
    "create unnamed category": (lambda db, u, i: create_category(db, u, " "), "InvalidName"),
    "get category": (lambda db, u, i: get_category(db, u, i["category"]), "done"),
    "get missing category": (lambda db, u, i: get_category(db, u, MISSING), "not found"),
    "get malformed category": (lambda db, u, i: get_category(db, u, "abc"), "not found"),
    "rename category": (lambda db, u, i: rename_category(db, u, i["category"], "New"), "done"),
    "rename missing category": (
        lambda db, u, i: rename_category(db, u, MISSING, "New"),
        "not found",
    ),
    "rename malformed category": (
        lambda db, u, i: rename_category(db, u, "abc", "New"),
        "not found",
    ),
    "rename to a duplicate category": (
        lambda db, u, i: rename_category(db, u, i["category"], "other"),
        "DuplicateName",
    ),
    "rename to no category name": (
        lambda db, u, i: rename_category(db, u, i["category"], " "),
        "InvalidName",
    ),
    "delete category": (lambda db, u, i: delete_category(db, u, i["category"]), "done"),
    "delete missing category": (lambda db, u, i: delete_category(db, u, MISSING), "not found"),
    "delete malformed category": (lambda db, u, i: delete_category(db, u, "abc"), "not found"),
    "list tags": (lambda db, u, i: list_tags(db, u), "done"),
    "create tag": (lambda db, u, i: create_tag(db, u, "New"), "done"),
    "create duplicate tag": (lambda db, u, i: create_tag(db, u, "exam"), "DuplicateName"),
    "create unnamed tag": (lambda db, u, i: create_tag(db, u, " "), "InvalidName"),
    "rename tag": (lambda db, u, i: rename_tag(db, u, i["tag"], "New"), "done"),
    "rename missing tag": (lambda db, u, i: rename_tag(db, u, MISSING, "New"), "not found"),
    "rename malformed tag": (lambda db, u, i: rename_tag(db, u, "abc", "New"), "not found"),
    "rename to a duplicate tag": (
        lambda db, u, i: rename_tag(db, u, i["tag"], "later"),
        "DuplicateName",
    ),
    "rename to no tag name": (lambda db, u, i: rename_tag(db, u, i["tag"], " "), "InvalidName"),
    "delete tag": (lambda db, u, i: delete_tag(db, u, i["tag"]), "done"),
    "delete missing tag": (lambda db, u, i: delete_tag(db, u, MISSING), "not found"),
    "delete malformed tag": (lambda db, u, i: delete_tag(db, u, "abc"), "not found"),
    "set category": (lambda db, u, i: set_category(db, u, i["keyword"], i["category"]), "done"),
    "clear category": (lambda db, u, i: set_category(db, u, i["keyword"], None), "done"),
    "set missing category": (
        lambda db, u, i: set_category(db, u, i["keyword"], MISSING),
        "not found",
    ),
    "set category of a missing keyword": (
        lambda db, u, i: set_category(db, u, MISSING, i["category"]),
        "not found",
    ),
    "set malformed category": (
        lambda db, u, i: set_category(db, u, i["keyword"], "abc"),
        "not found",
    ),
    "add tag": (lambda db, u, i: add_tag(db, u, i["keyword"], i["other_tag"]), "done"),
    "add a tag it has": (lambda db, u, i: add_tag(db, u, i["keyword"], i["tag"]), "done"),
    "add missing tag": (lambda db, u, i: add_tag(db, u, i["keyword"], MISSING), "not found"),
    "add tag to a missing keyword": (
        lambda db, u, i: add_tag(db, u, MISSING, i["tag"]),
        "not found",
    ),
    "add malformed tag": (lambda db, u, i: add_tag(db, u, i["keyword"], "abc"), "not found"),
    "remove tag": (lambda db, u, i: remove_tag(db, u, i["keyword"], i["tag"]), "done"),
    "remove missing tag": (
        lambda db, u, i: remove_tag(db, u, i["keyword"], MISSING),
        "not found",
    ),
    "remove malformed tag": (
        lambda db, u, i: remove_tag(db, u, i["keyword"], "abc"),
        "not found",
    ),
    "get keyword": (lambda db, u, i: get_keyword(db, u, i["keyword"]), "done"),
    "get missing keyword": (lambda db, u, i: get_keyword(db, u, MISSING), "not found"),
}


@pytest.mark.parametrize(("act", "ending"), SERVICE_CALLS.values(), ids=SERVICE_CALLS.keys())
def test_every_function_ends_its_transaction(db: Session, act: Call, ending: str) -> None:
    owned = make_owned(db, "a@example.test")
    # A second name to run into when renaming.
    db.add(Category(user_id=owned.account.id, name="Other", normalized_name="other"))
    db.commit()
    assert not db.in_transaction()

    try:
        result = act(db, owned.account.id, owned.ids())
        ended = "not found" if result is None or result is False else "done"
    except (DuplicateName, InvalidName) as refusal:
        ended = type(refusal).__name__

    assert not db.in_transaction()
    assert ended == ending


@pytest.mark.parametrize("body", [{}, {"category_id": 1}], ids=["missing", "number"])
def test_a_category_id_must_be_sent(
    client: TestClient, db: Session, body: dict[str, object]
) -> None:
    owned = make_owned(db, "a@example.test")
    sign_in_as(client, db, owned.account)
    before = snapshot(db)

    response = send(client, "PUT", f"/api/keywords/{owned.keyword}/category", body)

    assert response.status_code == 422
    assert response.json() == error_body("INVALID_INPUT", "category_id")
    assert snapshot(db) == before
