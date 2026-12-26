import asyncio
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient, Response
from sqlalchemy.exc import IntegrityError

from app.core.config import Settings
from app.db.models import Keyword as KeywordRow
from app.db.session import Session
from app.main import create_app
from app.services.keywords import Keyword, get_keyword, list_keywords
from tests.conftest import APP_URL, Account, make_account, make_session

# Fixed, with letters and digits, so that every other spelling of them really differs.
NEW = uuid.UUID("aaaaaaaa-bbbb-4ccc-8ddd-000000000002")
OLD = uuid.UUID("aaaaaaaa-bbbb-4ccc-8ddd-000000000001")
FOREIGN = uuid.UUID("aaaaaaaa-bbbb-4ccc-8ddd-000000000003")
UNKNOWN = uuid.UUID("aaaaaaaa-bbbb-4ccc-8ddd-000000000009")

NEW_AT = datetime(2026, 1, 2, tzinfo=UTC)
OLD_AT = datetime(2026, 1, 1, tzinfo=UTC)
FOREIGN_AT = datetime(2026, 1, 3, tzinfo=UTC)


@dataclass(frozen=True)
class Learners:
    a: Account
    b: Account


def add_keyword(
    db: Session, owner: Account, keyword_id: uuid.UUID, text: str, created_at: datetime
) -> None:
    db.add(KeywordRow(id=keyword_id, user_id=owner.id, text=text, created_at=created_at))
    db.commit()


@pytest.fixture
def learners(db: Session) -> Learners:
    a = make_account(db, "a@example.test")
    b = make_account(db, "b@example.test")
    add_keyword(db, a, OLD, "cũ", OLD_AT)
    add_keyword(db, a, NEW, "mới", NEW_AT)
    add_keyword(db, b, FOREIGN, "của B", FOREIGN_AT)
    return Learners(a, b)


def sign_in_as(client: TestClient, db: Session, account: Account) -> None:
    client.cookies.clear()
    client.cookies.set("session", make_session(db, account))


def error_body(code: str) -> dict[str, dict[str, str | None]]:
    return {"error": {"code": code, "field": None}}


def listed(response: Response) -> list[tuple[str, str, datetime]]:
    """The items of a list response, after checking that nothing else is in it."""
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"items"}
    assert all(set(item) == {"id", "text", "created_at"} for item in body["items"])
    # A time without a zone would not be equal to the aware times that were inserted.
    return [
        (item["id"], item["text"], datetime.fromisoformat(item["created_at"]))
        for item in body["items"]
    ]


def test_the_list_holds_only_the_users_keywords_newest_first(
    db: Session, learners: Learners
) -> None:
    assert [keyword.text for keyword in list_keywords(db, learners.a.id)] == ["mới", "cũ"]


def test_keywords_of_the_same_moment_are_listed_by_descending_id(db: Session) -> None:
    owner = make_account(db)
    for number in (2, 5, 1, 4, 3):
        add_keyword(db, owner, uuid.UUID(int=number), f"keyword {number}", NEW_AT)

    found = list_keywords(db, owner.id)

    assert [keyword.id.int for keyword in found] == [5, 4, 3, 2, 1]


def test_an_account_without_keywords_has_an_empty_list(db: Session, learners: Learners) -> None:
    empty = make_account(db, "empty@example.test")

    assert list_keywords(db, empty.id) == []


@pytest.mark.parametrize("spelling", [str(NEW), str(NEW).upper()], ids=["lower", "upper"])
def test_the_user_gets_their_own_keyword(db: Session, learners: Learners, spelling: str) -> None:
    assert get_keyword(db, learners.a.id, spelling) == Keyword(NEW, "mới", NEW_AT)


@pytest.mark.parametrize("keyword_id", [FOREIGN, UNKNOWN], ids=["foreign", "unknown"])
def test_another_users_keyword_is_not_found_like_a_missing_one(
    db: Session, learners: Learners, keyword_id: uuid.UUID
) -> None:
    assert get_keyword(db, learners.a.id, str(keyword_id)) is None


# Most of these are built from a real ID, so that a lenient parser would find the row.
MALFORMED: dict[str, Callable[[str], str]] = {
    "letters": lambda _: "abc",
    "empty": lambda _: "",
    "injection": lambda _: "1' OR '1'='1",
    "braces": lambda own: f"{{{own}}}",
    "urn": lambda own: f"urn:uuid:{own}",
    "no-hyphens": lambda own: own.replace("-", ""),
    "newline": lambda own: f"{own}\n",
    "spaces": lambda own: f" {own} ",
    "full-width-digit": lambda own: f"{own[:-1]}\uff12",
}


@pytest.mark.parametrize("spell", MALFORMED.values(), ids=MALFORMED.keys())
def test_a_malformed_id_finds_nothing(
    db: Session, learners: Learners, spell: Callable[[str], str]
) -> None:
    assert get_keyword(db, learners.a.id, spell(str(NEW))) is None


def test_listing_leaves_no_transaction_open(db: Session, learners: Learners) -> None:
    assert not db.in_transaction()

    list_keywords(db, learners.a.id)

    assert not db.in_transaction()


@pytest.mark.parametrize(
    "keyword_id", [str(NEW), str(UNKNOWN), "abc"], ids=["found", "missing", "malformed"]
)
def test_getting_leaves_no_transaction_open(
    db: Session, learners: Learners, keyword_id: str
) -> None:
    assert not db.in_transaction()

    get_keyword(db, learners.a.id, keyword_id)

    assert not db.in_transaction()


def test_the_database_refuses_a_blank_keyword(db: Session, learners: Learners) -> None:
    with pytest.raises(IntegrityError, match="ck_keyword_text_not_blank"):
        add_keyword(db, learners.a, UNKNOWN, " \n ", NEW_AT)
    db.rollback()

    assert [keyword.text for keyword in list_keywords(db, learners.a.id)] == ["mới", "cũ"]


def test_each_session_lists_only_its_own_keywords(
    client: TestClient, db: Session, learners: Learners
) -> None:
    sign_in_as(client, db, learners.a)
    first = client.get("/api/keywords")
    sign_in_as(client, db, learners.b)
    second = client.get("/api/keywords")

    assert listed(first) == [(str(NEW), "mới", NEW_AT), (str(OLD), "cũ", OLD_AT)]
    assert listed(second) == [(str(FOREIGN), "của B", FOREIGN_AT)]


@pytest.mark.parametrize("path", ["/api/keywords", f"/api/keywords/{NEW}"], ids=["list", "one"])
def test_keywords_need_a_session(client: TestClient, learners: Learners, path: str) -> None:
    response = client.get(path)

    assert response.status_code == 401
    assert response.json() == error_body("UNAUTHENTICATED")


def test_another_accounts_keyword_answers_like_a_missing_or_malformed_one(
    client: TestClient, db: Session, learners: Learners
) -> None:
    sign_in_as(client, db, learners.a)

    def visible(keyword_id: str) -> tuple[int, bytes, list[tuple[str, str]]]:
        response = client.get(f"/api/keywords/{keyword_id}")
        headers = [item for item in response.headers.multi_items() if item[0] != "date"]
        return response.status_code, response.content, sorted(headers)

    own = client.get(f"/api/keywords/{NEW}")
    foreign = visible(str(FOREIGN))

    # Without this, a route that finds nothing at all would pass.
    assert own.status_code == 200
    assert set(own.json()) == {"id", "text", "created_at"}
    assert (own.json()["id"], own.json()["text"]) == (str(NEW), "mới")
    assert datetime.fromisoformat(own.json()["created_at"]) == NEW_AT
    assert foreign == visible(str(UNKNOWN)) == visible("abc")
    assert foreign[0] == 404
    assert client.get(f"/api/keywords/{FOREIGN}").json() == error_body("NOT_FOUND")


def test_a_user_id_parameter_changes_nothing(
    client: TestClient, db: Session, learners: Learners
) -> None:
    sign_in_as(client, db, learners.a)

    response = client.get("/api/keywords", params={"user_id": str(learners.b.id)})

    assert [text for _, text, _ in listed(response)] == ["mới", "cũ"]


def test_many_simultaneous_lists_are_all_answered(
    settings: Settings, db: Session, learners: Learners
) -> None:
    token = make_session(db, learners.a)
    app = create_app(settings)

    async def request_all() -> list[Response]:
        # One event loop and its real thread pool, as in the server.
        async with (
            app.router.lifespan_context(app),
            AsyncClient(
                transport=ASGITransport(app),
                base_url=APP_URL,
                cookies={"session": token},
                timeout=None,
            ) as client,
        ):
            return await asyncio.gather(*(client.get("/api/keywords") for _ in range(100)))

    responses = asyncio.run(request_all())

    assert [response.status_code for response in responses] == [200] * 100
