import asyncio
import json
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from httpx2 import ASGITransport, AsyncClient, Response
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.core.config import Settings
from app.db.models import Keyword as KeywordRow
from app.db.session import Session
from app.main import create_app
from app.services.keywords import (
    InvalidKeywordText,
    KeywordDetail,
    create_keyword,
    get_keyword,
    list_keywords,
)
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


def error_body(code: str, field: str | None = None) -> dict[str, dict[str, str | None]]:
    return {"error": {"code": code, "field": field}}


def listed(response: Response) -> list[tuple[str, str, datetime]]:
    """The items of a list response, after checking that nothing else is in it."""
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"items"}
    fields = {"id", "text", "created_at", "study_status", "enrichment"}
    assert all(set(item) == fields for item in body["items"])
    assert all(item["study_status"] == "new" for item in body["items"])
    assert all(item["enrichment"] is None for item in body["items"])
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
    expected = KeywordDetail(NEW, "mới", NEW_AT, "new", None, None, [], None)

    assert get_keyword(db, learners.a.id, spelling) == expected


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
    fields = {"id", "text", "created_at", "study_status", "enrichment"}
    assert set(own.json()) == {*fields, "category", "tags", "summary"}
    assert (own.json()["category"], own.json()["tags"]) == (None, [])
    assert (own.json()["enrichment"], own.json()["summary"]) == (None, None)
    assert own.json()["study_status"] == "new"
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


def post_keyword(client: TestClient, body: object, origin: str = APP_URL) -> Response:
    # json.dumps writes non-ASCII characters as escapes, so even a lone surrogate can be sent.
    response: Response = client.post(
        "/api/keywords",
        content=json.dumps(body),
        headers={"Content-Type": "application/json", "Origin": origin},
    )
    return response


def stored_texts(db: Session) -> list[str]:
    texts = list(db.scalars(select(KeywordRow.text)))
    db.commit()
    return texts


def keyword_count(db: Session) -> int:
    count = db.scalars(select(func.count()).select_from(KeywordRow)).one()
    db.commit()
    return count


def test_adding_a_keyword(client: TestClient, db: Session, learners: Learners) -> None:
    sign_in_as(client, db, learners.a)

    response = post_keyword(client, {"text": "spaced repetition"})

    assert response.status_code == 201
    body = response.json()
    assert set(body) == {"id", "text", "created_at", "study_status", "enrichment"}
    assert (body["text"], body["study_status"]) == ("spaced repetition", "new")
    assert body["enrichment"] is None
    assert datetime.fromisoformat(body["created_at"]).tzinfo is not None
    assert client.get("/api/keywords").json()["items"][0] == body
    one = client.get(f"/api/keywords/{body['id']}")
    detail: dict[str, object] = {**body, "category": None, "tags": [], "summary": None}
    assert (one.status_code, one.json()) == (200, detail)


def test_only_the_ends_are_trimmed(client: TestClient, db: Session) -> None:
    sign_in_as(client, db, make_account(db))

    response = post_keyword(client, {"text": "  Học  Máy \n"})

    assert response.status_code == 201
    assert response.json()["text"] == "Học  Máy"
    assert stored_texts(db) == ["Học  Máy"]


@pytest.mark.parametrize(
    ("sent", "kept"),
    [
        ("a" * 300, "a" * 300),
        ("😀" * 300, "😀" * 300),
        # U+1EA1, one precomposed code point.
        ("  " + "\u1ea1" * 300 + "  ", "\u1ea1" * 300),
    ],
    ids=["ascii", "emoji", "precomposed with spaces"],
)
def test_text_at_the_limit_is_kept(client: TestClient, db: Session, sent: str, kept: str) -> None:
    sign_in_as(client, db, make_account(db))

    response = post_keyword(client, {"text": sent})

    assert response.status_code == 201
    assert response.json()["text"] == kept
    assert stored_texts(db) == [kept]


def link_of(length: int, start: str = "https://") -> str:
    return start + "a" * (length - len(start))


@pytest.mark.parametrize(
    ("sent", "kept"),
    [
        (link_of(2048), link_of(2048)),
        (link_of(2048, "HTTP://"), link_of(2048, "HTTP://")),
        ("  " + link_of(2048) + "  ", link_of(2048)),
    ],
    ids=["https", "upper-case http", "with spaces around"],
)
def test_a_link_may_be_longer(client: TestClient, db: Session, sent: str, kept: str) -> None:
    sign_in_as(client, db, make_account(db))

    response = post_keyword(client, {"text": sent})

    assert response.status_code == 201
    assert response.json()["text"] == kept
    assert stored_texts(db) == [kept]


REFUSED_BODIES: dict[str, dict[str, object]] = {
    "empty": {"text": ""},
    "spaces": {"text": "   "},
    "unicode spaces": {"text": "\u00a0\u3000"},
    "too long": {"text": "a" * 301},
    "too many emoji": {"text": "😀" * 301},
    "link too long": {"text": link_of(2049)},
    "link followed by a note": {"text": link_of(296) + " note"},
    "too long ftp address": {"text": link_of(301, "ftp://")},
    "nul": {"text": "a\u0000b"},
    "lone surrogate": {"text": "a\ud800b"},
    "missing": {},
    "null": {"text": None},
    "number": {"text": 1},
}


@pytest.mark.parametrize("body", REFUSED_BODIES.values(), ids=REFUSED_BODIES.keys())
def test_refused_text(client: TestClient, db: Session, body: dict[str, object]) -> None:
    sign_in_as(client, db, make_account(db))

    response = post_keyword(client, body)

    assert response.status_code == 422
    assert response.json() == error_body("INVALID_INPUT", "text")
    assert keyword_count(db) == 0


def test_the_same_text_twice_makes_two_keywords(client: TestClient, db: Session) -> None:
    sign_in_as(client, db, make_account(db))

    first = post_keyword(client, {"text": "osmosis"})
    second = post_keyword(client, {"text": "osmosis"})

    assert (first.status_code, second.status_code) == (201, 201)
    assert first.json()["id"] != second.json()["id"]
    assert keyword_count(db) == 2


def test_an_added_keyword_stays_private(
    client: TestClient, db: Session, learners: Learners
) -> None:
    sign_in_as(client, db, learners.a)
    added = post_keyword(client, {"text": "only for A"})
    assert added.status_code == 201
    keyword_id = added.json()["id"]

    sign_in_as(client, db, learners.b)

    assert listed(client.get("/api/keywords")) == [(str(FOREIGN), "của B", FOREIGN_AT)]
    one = client.get(f"/api/keywords/{keyword_id}")
    assert one.status_code == 404
    assert one.json() == error_body("NOT_FOUND")


def test_the_owner_comes_from_the_session(
    client: TestClient, db: Session, learners: Learners
) -> None:
    sign_in_as(client, db, learners.a)

    response = post_keyword(client, {"text": "mine", "user_id": str(learners.b.id)})

    assert response.status_code == 201
    keyword_id = response.json()["id"]
    assert keyword_id in [item[0] for item in listed(client.get("/api/keywords"))]
    sign_in_as(client, db, learners.b)
    assert keyword_id not in [item[0] for item in listed(client.get("/api/keywords"))]


def test_adding_needs_a_session(client: TestClient, db: Session) -> None:
    response = post_keyword(client, {"text": "osmosis"})

    assert response.status_code == 401
    assert response.json() == error_body("UNAUTHENTICATED")
    assert keyword_count(db) == 0


def test_adding_needs_our_origin(client: TestClient, db: Session) -> None:
    sign_in_as(client, db, make_account(db))

    response = post_keyword(client, {"text": "osmosis"}, origin="https://evil.test")

    assert response.status_code == 403
    assert response.json() == error_body("FORBIDDEN_ORIGIN")
    assert keyword_count(db) == 0


def test_create_keyword_ends_its_transaction(db: Session) -> None:
    owner = make_account(db)
    assert not db.in_transaction()

    create_keyword(db, owner.id, "osmosis", enrich=False)

    assert not db.in_transaction()

    with pytest.raises(InvalidKeywordText):
        create_keyword(db, owner.id, "   ", enrich=False)

    assert not db.in_transaction()


# Python's strip() and the database's idea of a blank text might disagree about these.
UNUSUAL_SPACES = ["\u0085", "\u001c", "\u180e", "\u200b", "\u2060", "\ufeff"]


@pytest.mark.parametrize(
    "character", UNUSUAL_SPACES, ids=[f"U+{ord(c):04X}" for c in UNUSUAL_SPACES]
)
def test_unusual_spaces_never_cause_a_server_error(
    client: TestClient, db: Session, character: str
) -> None:
    sign_in_as(client, db, make_account(db))

    response = post_keyword(client, {"text": character})

    assert response.status_code in (201, 422)
    if response.status_code == 201:
        assert stored_texts(db) == [character]
    else:
        assert response.json() == error_body("INVALID_INPUT", "text")
        assert keyword_count(db) == 0
