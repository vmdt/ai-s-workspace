import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, select, text, update

from app.core.config import Settings
from app.db.models import EnrichmentRun, Keyword, Source, Summary, UserSession
from app.db.session import Session
from app.main import create_app
from app.services.enrichment import (
    InvalidResult,
    NewSource,
    RunError,
    claimed_text,
    fail_run,
    list_progress,
    return_run,
    save_result,
    start_writing,
)
from app.services.enrichment_queue import ClaimedRun, claim_next
from app.services.keywords import create_keyword
from tests.conftest import APP_URL, make_account
from tests.integration.enrichment_support import (
    SOURCES,
    add_result,
    add_run,
    assert_claim_is_refused,
    queue,
    row,
    snapshot,
)
from tests.integration.label_support import CREATED_AT, add_keyword, fetch, table
from tests.integration.test_keywords import error_body, post_keyword, sign_in_as

PATH = "/api/enrichment-status"
LATER = CREATED_AT + timedelta(minutes=1)
QUEUED = {"state": "queued", "step": None, "error_code": None}
SUCCEEDED = {"state": "succeeded", "step": None, "error_code": None}
FAILURE = "the database is gone"


@contextmanager
def client_with_enrichment(settings: Settings, enabled: bool) -> Iterator[TestClient]:
    """A client of an app with enrichment switched on or off, whatever the environment says."""
    app = create_app(settings.model_copy(update={"enrichment_enabled": enabled}))
    with TestClient(
        app, base_url=APP_URL, headers={"Origin": APP_URL}, raise_server_exceptions=False
    ) as client:
        yield client


@contextmanager
def failing_statements(db: Session, start: str = "") -> Iterator[None]:
    """Make every statement that begins with `start` raise."""

    def refuse(connection: object, cursor: object, statement: str, *rest: object) -> None:
        if statement.startswith(start):
            raise RuntimeError(FAILURE)

    engine = db.get_bind()
    event.listen(engine, "before_cursor_execute", refuse)
    try:
        yield
    finally:
        event.remove(engine, "before_cursor_execute", refuse)


def claim(db: Session) -> ClaimedRun:
    claimed = claim_next(db, 100)
    assert claimed is not None
    return claimed


def item(keyword_id: uuid.UUID, keyword_text: str, enrichment: dict[str, str | None]) -> object:
    return {"keyword_id": str(keyword_id), "keyword_text": keyword_text, **enrichment}


@pytest.mark.parametrize("sent", ["spaced repetition", "https://example.test/a and a note"])
def test_saving_queues_a_run(settings: Settings, db: Session, sent: str) -> None:
    owner = make_account(db)

    with client_with_enrichment(settings, True) as client:
        sign_in_as(client, db, owner)
        response = post_keyword(client, {"text": sent})

        assert response.status_code == 201
        added = response.json()
        assert added["enrichment"] == QUEUED
        keyword_id = uuid.UUID(added["id"])
        assert fetch(client, "/api/keywords")["items"] == [added]
        assert fetch(client, f"/api/keywords/{keyword_id}")["enrichment"] == QUEUED
        assert fetch(client, f"/api/keywords/{keyword_id}")["summary"] is None
        assert fetch(client, PATH) == {"items": [item(keyword_id, sent, QUEUED)]}

    [run] = table(db, EnrichmentRun)
    assert (run["user_id"], run["keyword_id"]) == (owner.id, keyword_id)
    assert (run["state"], run["claims"]) == ("queued", 0)
    assert (run["step"], run["error_code"]) == (None, None)
    assert (run["claim_token"], run["claimed_until"]) == (None, None)
    assert (run["started_at"], run["finished_at"]) == (None, None)


@pytest.mark.parametrize(
    ("enabled", "sent"),
    [
        (True, "https://example.test/private?token=1"),
        (True, "  HTTP://example.test  "),
        (False, "spaced repetition"),
        (False, "https://example.test"),
    ],
    ids=["link", "upper-case link with spaces", "off", "link while off"],
)
def test_what_gets_no_run(settings: Settings, db: Session, enabled: bool, sent: str) -> None:
    with client_with_enrichment(settings, enabled) as client:
        sign_in_as(client, db, make_account(db))
        response = post_keyword(client, {"text": sent})

        assert response.status_code == 201
        assert response.json()["enrichment"] is None
        assert fetch(client, PATH) == {"items": []}

    assert table(db, EnrichmentRun) == []
    assert len(table(db, Keyword)) == 1


def test_keyword_and_run_are_saved_together(db: Session) -> None:
    owner = make_account(db)

    with (
        failing_statements(db, "INSERT INTO enrichment_run"),
        pytest.raises(RuntimeError, match=FAILURE),
    ):
        create_keyword(db, owner.id, "osmosis", enrich=True)

    assert not db.in_transaction()
    assert table(db, Keyword) == []
    assert table(db, EnrichmentRun) == []


def test_saving_a_result(settings: Settings, db: Session) -> None:
    owner = make_account(db)
    definition = "Thẩm thấu (osmosis) là sự khuếch tán của nước. Nước đi qua màng."
    # Neither the titles nor the addresses are in order, so only the given order can give it.
    sources = [
        NewSource("Middle", "https://c.example.test"),
        NewSource("Zebra", "http://a.example.test/page"),
        NewSource("Apple", "https://b.example.test"),
    ]

    with client_with_enrichment(settings, True) as client:
        sign_in_as(client, db, owner)
        added = post_keyword(client, {"text": "osmosis"}).json()
        keyword_id = uuid.UUID(added["id"])
        claimed = claim(db)
        assert claimed_text(db, owner.id, claimed.id, claimed.token) == "osmosis"
        assert start_writing(db, owner.id, claimed.id, claimed.token) is True
        writing = {"state": "processing", "step": "writing", "error_code": None}
        assert fetch(client, PATH) == {"items": [item(keyword_id, "osmosis", writing)]}

        saved = save_result(db, owner.id, claimed.id, claimed.token, definition, "a-model", sources)

        assert saved is True
        expected: dict[str, object] = {
            **added,
            "enrichment": SUCCEEDED,
            "category": None,
            "tags": [],
            "summary": {
                "definition": definition,
                "sources": [{"title": source.title, "url": source.url} for source in sources],
            },
        }
        assert fetch(client, f"/api/keywords/{keyword_id}") == expected
        assert fetch(client, "/api/keywords")["items"] == [{**added, "enrichment": SUCCEEDED}]
        assert fetch(client, PATH) == {"items": [item(keyword_id, "osmosis", SUCCEEDED)]}
        before = snapshot(db)

        again = save_result(db, owner.id, claimed.id, claimed.token, "Other.", "b", SOURCES)

        assert again is False
        assert snapshot(db) == before
        assert fetch(client, f"/api/keywords/{keyword_id}") == expected

    [summary] = table(db, Summary)
    assert (summary["user_id"], summary["keyword_id"], summary["run_id"]) == (
        owner.id,
        keyword_id,
        claimed.id,
    )
    assert (summary["definition"], summary["model"]) == (definition, "a-model")
    stored = sorted(table(db, Source), key=lambda source: source["position"])
    assert [
        (s["user_id"], s["summary_id"], s["position"], s["title"], s["url"]) for s in stored
    ] == [
        (owner.id, summary["id"], position, source.title, source.url)
        for position, source in enumerate(sources, start=1)
    ]
    assert row(db, Keyword, keyword_id)["current_summary_id"] == summary["id"]
    run = row(db, EnrichmentRun, claimed.id)
    assert (run["state"], run["step"], run["error_code"]) == ("succeeded", None, None)
    assert (run["claim_token"], run["claimed_until"], run["claims"]) == (None, None, 1)
    assert run["finished_at"] is not None


def test_a_save_that_fails_saves_nothing(db: Session) -> None:
    owner = make_account(db)
    queue(db, owner)
    claimed = claim(db)
    before = snapshot(db)

    # The last statement: the run, the summary and its sources were already written.
    with (
        failing_statements(db, "UPDATE keyword"),
        pytest.raises(RuntimeError, match=FAILURE),
    ):
        save_result(db, owner.id, claimed.id, claimed.token, "A definition.", "a", SOURCES)

    assert not db.in_transaction()
    assert snapshot(db) == before
    assert save_result(db, owner.id, claimed.id, claimed.token, "A.", "a", SOURCES) is True


def with_source(title: str, url: str) -> tuple[str, list[NewSource]]:
    """A good definition and source, followed by the source under test."""
    return "A definition.", [*SOURCES, NewSource(title, url)]


NUL, SURROGATE = "\x00", "\ud800"
INVALID_RESULTS: dict[str, tuple[str, list[NewSource]]] = {
    "no sources": ("SECRET definition", []),
    "empty definition": ("", SOURCES),
    "blank definition": (" \n\t ", SOURCES),
    "NUL in the definition": (f"SECRET{NUL}", SOURCES),
    "surrogate in the definition": (f"SECRET{SURROGATE}", SOURCES),
    "empty title": with_source("", "https://secret.example.test"),
    "blank title": with_source("  ", "https://secret.example.test"),
    "NUL in the title": with_source(f"SECRET{NUL}", "https://example.test"),
    "surrogate in the title": with_source(f"SECRET{SURROGATE}", "https://example.test"),
    "NUL in the address": with_source("SECRET", f"https://secret.test/{NUL}"),
    "surrogate in the address": with_source("SECRET", f"https://secret.test/{SURROGATE}"),
    "script address": with_source("SECRET", "javascript:alert('SECRET')"),
    "upper-case scheme": with_source("SECRET", "HTTPS://secret.example.test"),
    "space before the scheme": with_source("SECRET", " https://secret.example.test"),
    "ftp address": with_source("SECRET", "ftp://secret.example.test"),
    "empty address": with_source("SECRET", ""),
}


@pytest.mark.parametrize(
    ("definition", "sources"), INVALID_RESULTS.values(), ids=INVALID_RESULTS.keys()
)
def test_an_invalid_result_is_refused(
    db: Session, definition: str, sources: list[NewSource]
) -> None:
    owner = make_account(db)
    queue(db, owner)
    claimed = claim(db)
    before = snapshot(db)

    # Any SQL would raise another error.
    with failing_statements(db), pytest.raises(InvalidResult) as raised:
        save_result(db, owner.id, claimed.id, claimed.token, definition, "a", sources)

    assert str(raised.value) == "The result cannot be saved."
    assert raised.value.args == ("The result cannot be saved.",)
    assert (raised.value.__cause__, raised.value.__context__) == (None, None)
    assert not db.in_transaction()
    assert snapshot(db) == before
    assert claimed_text(db, owner.id, claimed.id, claimed.token) == "osmosis"
    assert save_result(db, owner.id, claimed.id, claimed.token, "A.", "a", SOURCES) is True


ERRORS: list[RunError] = [
    "SEARCH_UNAVAILABLE",
    "AI_UNAVAILABLE",
    "NO_SOURCES",
    "AI_REFUSED",
    "REQUEST_REJECTED",
    "INTERRUPTED",
]


@pytest.mark.parametrize("error", ERRORS)
def test_failing(client: TestClient, db: Session, error: RunError) -> None:
    owner = make_account(db)
    sign_in_as(client, db, owner)
    keyword_id, run_id = queue(db, owner)
    claimed = claim(db)
    assert start_writing(db, owner.id, run_id, claimed.token) is True

    assert fail_run(db, owner.id, run_id, claimed.token, error) is True

    failed: dict[str, str | None] = {"state": "failed", "step": None, "error_code": error}
    assert fetch(client, PATH) == {"items": [item(keyword_id, "osmosis", failed)]}
    [listed] = fetch(client, "/api/keywords")["items"]
    assert listed["enrichment"] == failed
    detail = fetch(client, f"/api/keywords/{keyword_id}")
    assert (detail["enrichment"], detail["summary"]) == (failed, None)
    run = row(db, EnrichmentRun, run_id)
    assert (run["claim_token"], run["claimed_until"], run["step"]) == (None, None, None)
    assert run["finished_at"] is not None
    assert_claim_is_refused(db, owner.id, run_id, claimed.token)


def test_progress_order(client: TestClient, db: Session) -> None:
    owner = make_account(db)
    sign_in_as(client, db, owner)
    keywords: list[Keyword] = []
    runs: list[EnrichmentRun] = []

    def add(number: int, name: str, **values: object) -> None:
        keyword_id = uuid.UUID(int=number)
        keywords.append(Keyword(id=keyword_id, user_id=owner.id, text=name))
        runs.append(
            EnrichmentRun(
                id=uuid.UUID(int=number), user_id=owner.id, keyword_id=keyword_id, **values
            )
        )

    def minutes(count: int) -> datetime:
        return CREATED_AT + timedelta(minutes=count)

    # More unfinished runs than the 50 that limit the finished ones. 37 scrambles the order.
    for step in range(51):
        place = step * 37 % 51
        state = {"state": "processing", "step": "searching"} if place == 3 else {}
        add(100 + step, f"unfinished {place}", created_at=minutes(place), **state)
    # Two of the same moment, saved with the higher ID first.
    add(202, "tie second", created_at=minutes(60))
    add(201, "tie first", created_at=minutes(60))
    # Saved first to last, but finished last to first.
    for place in range(55):
        outcome = (
            {"state": "failed", "error_code": "NO_SOURCES"} if place % 2 else {"state": "succeeded"}
        )
        add(
            300 + place,
            f"finished {place}",
            created_at=minutes(place - 1000),
            finished_at=minutes(2000 - place),
            **outcome,
        )
    db.add_all(keywords)
    db.flush()
    db.add_all(runs)
    db.commit()

    items = fetch(client, PATH)["items"]

    assert [found["keyword_text"] for found in items] == [
        *(f"unfinished {place}" for place in range(51)),
        "tie first",
        "tie second",
        *(f"finished {place}" for place in range(50)),
    ]
    assert [progress.keyword_text for progress in list_progress(db, owner.id)] == [
        found["keyword_text"] for found in items
    ]


def test_only_the_latest_run_shows(client: TestClient, db: Session) -> None:
    owner = make_account(db)
    sign_in_as(client, db, owner)
    again = add_keyword(db, owner, "queued again", CREATED_AT)
    add_run(
        db,
        owner.id,
        again,
        state="failed",
        error_code="NO_SOURCES",
        created_at=CREATED_AT,
        finished_at=CREATED_AT,
    )
    add_run(db, owner.id, again, created_at=LATER)
    broken = add_keyword(db, owner, "failed later", LATER)
    add_run(db, owner.id, broken, state="succeeded", created_at=CREATED_AT, finished_at=LATER)
    add_run(
        db,
        owner.id,
        broken,
        state="failed",
        error_code="AI_REFUSED",
        created_at=LATER,
        finished_at=CREATED_AT,
    )
    failed: dict[str, str | None] = {"state": "failed", "step": None, "error_code": "AI_REFUSED"}

    assert fetch(client, PATH) == {
        "items": [item(again, "queued again", QUEUED), item(broken, "failed later", failed)]
    }
    listed = fetch(client, "/api/keywords")["items"]
    assert [(found["text"], found["enrichment"]) for found in listed] == [
        ("failed later", failed),
        ("queued again", QUEUED),
    ]
    assert fetch(client, f"/api/keywords/{again}")["enrichment"] == QUEUED
    assert fetch(client, f"/api/keywords/{broken}")["enrichment"] == failed


def test_another_accounts_enrichment(client: TestClient, db: Session) -> None:
    a = make_account(db, "a@example.test")
    b = make_account(db, "b@example.test")
    # B's run is the oldest, so it is the one claimed.
    claimed_keyword, claimed_run = queue(db, b, "B claimed", CREATED_AT)
    claimed = claim(db)
    assert (claimed.id, claimed.user_id) == (claimed_run, b.id)
    queued_keyword, _ = queue(db, b, "B queued", LATER)
    done_keyword = add_keyword(db, b, "B done", LATER)
    add_result(db, b.id, done_keyword, "B's definition.")
    own_keyword, _ = queue(db, a, "A queued", LATER)

    sign_in_as(client, db, a)

    assert fetch(client, PATH) == {"items": [item(own_keyword, "A queued", QUEUED)]}
    assert [found["id"] for found in fetch(client, "/api/keywords")["items"]] == [str(own_keyword)]
    for keyword_id in (claimed_keyword, queued_keyword, done_keyword):
        response = client.get(f"/api/keywords/{keyword_id}")
        assert response.status_code == 404
        assert response.json() == error_body("NOT_FOUND")
    assert_claim_is_refused(db, a.id, claimed_run, claimed.token)

    # The token was right all along: only the account was wrong.
    assert claimed_text(db, b.id, claimed_run, claimed.token) == "B claimed"
    sign_in_as(client, db, b)
    assert [found["keyword_text"] for found in fetch(client, PATH)["items"]] == [
        "B claimed",
        "B queued",
        "B done",
    ]


def test_every_query_filters_by_owner(client: TestClient, db: Session) -> None:
    """The foreign keys keep two accounts apart. Each query must do so without them too."""
    a = make_account(db, "a@example.test")
    b = make_account(db, "b@example.test")
    bare = add_keyword(db, a, "A bare", CREATED_AT)
    borrowing = add_keyword(db, a, "A borrowing", CREATED_AT - timedelta(minutes=1))
    done = add_keyword(db, a, "A done", CREATED_AT - timedelta(minutes=2))
    _, own_summary = add_result(db, a.id, done, "A's definition.")
    secret = add_keyword(db, b, "B secret")
    _, foreign_summary = add_result(db, b.id, secret, "B's definition.")

    # Rows that the foreign keys refuse. The setting ends with the transaction.
    a_on_b, b_on_a = uuid.uuid4(), uuid.uuid4()
    a_token, b_token = uuid.uuid4(), uuid.uuid4()
    db.execute(text("set local session_replication_role = replica"))
    for run_id, user_id, keyword_id, token in (
        (a_on_b, a.id, secret, a_token),
        (b_on_a, b.id, bare, b_token),
    ):
        db.add(
            EnrichmentRun(
                id=run_id,
                user_id=user_id,
                keyword_id=keyword_id,
                state="processing",
                step="searching",
                claim_token=token,
            )
        )
    for user_id, summary_id in ((b.id, own_summary), (a.id, foreign_summary)):
        db.add(
            Source(
                user_id=user_id,
                summary_id=summary_id,
                position=2,
                title="Planted",
                url="https://planted.example.test",
            )
        )
    db.execute(
        update(Keyword).where(Keyword.id == borrowing).values(current_summary_id=foreign_summary)
    )
    db.commit()
    sign_in_as(client, db, a)

    assert fetch(client, PATH) == {"items": [item(done, "A done", SUCCEEDED)]}
    listed = fetch(client, "/api/keywords")["items"]
    assert [(found["text"], found["enrichment"]) for found in listed] == [
        ("A bare", None),
        ("A borrowing", None),
        ("A done", SUCCEEDED),
    ]
    assert fetch(client, f"/api/keywords/{bare}")["enrichment"] is None
    assert fetch(client, f"/api/keywords/{borrowing}")["summary"] is None
    assert fetch(client, f"/api/keywords/{done}")["summary"] == {
        "definition": "A's definition.",
        "sources": [{"title": "Source of A's definition.", "url": "https://example.test/page"}],
    }
    # A's run on B's keyword, and B's run on A's keyword.
    assert claimed_text(db, a.id, a_on_b, a_token) is None
    assert claimed_text(db, a.id, b_on_a, b_token) is None

    # Saving for A's run on B's keyword must not change B's keyword.
    db.execute(text("set local session_replication_role = replica"))
    assert save_result(db, a.id, a_on_b, a_token, "A.", "a-model", SOURCES) is True
    assert row(db, Keyword, secret)["current_summary_id"] == foreign_summary


def test_progress_needs_a_session(client: TestClient, db: Session) -> None:
    queue(db, make_account(db))

    response = client.get(PATH)

    assert response.status_code == 401
    assert response.json() == error_body("UNAUTHENTICATED")


def test_asking_does_not_renew_the_session(client: TestClient, db: Session) -> None:
    sign_in_as(client, db, make_account(db))
    db.execute(text("update session set renewed_at = now() - interval '2 days'"))
    db.commit()
    times = select(UserSession.renewed_at, UserSession.expires_at)
    before = db.execute(times).one()
    db.commit()

    response = client.get(PATH)

    assert response.status_code == 200
    assert db.execute(times).one() == before
    db.commit()


def test_every_function_ends_its_transaction(db: Session) -> None:
    owner = make_account(db)
    for number in range(3):
        queue(db, owner, f"keyword {number}", CREATED_AT + timedelta(minutes=number))
    stranger, wrong = uuid.uuid4(), uuid.uuid4()

    def ended[Result](result: Result) -> Result:
        assert not db.in_transaction()
        return result

    assert len(ended(list_progress(db, owner.id))) == 3

    first = ended(claim(db))
    assert ended(claimed_text(db, owner.id, first.id, first.token)) == "keyword 0"
    assert ended(start_writing(db, owner.id, first.id, first.token)) is True
    assert ended(return_run(db, owner.id, first.id, first.token, count_claim=False)) is True
    first = ended(claim(db))
    assert ended(fail_run(db, owner.id, first.id, first.token, "NO_SOURCES")) is True
    second = ended(claim(db))
    saved = save_result(db, owner.id, second.id, second.token, "A.", "a-model", SOURCES)
    assert ended(saved) is True

    third = ended(claim(db))
    assert ended(claim_next(db, 100)) is None
    assert ended(claim_next(db, 0)) is None
    assert ended(list_progress(db, stranger)) == []
    assert ended(claimed_text(db, owner.id, third.id, wrong)) is None
    assert ended(start_writing(db, owner.id, third.id, wrong)) is False
    assert ended(save_result(db, owner.id, third.id, wrong, "A.", "a-model", SOURCES)) is False
    assert ended(fail_run(db, owner.id, third.id, wrong, "NO_SOURCES")) is False
    assert ended(return_run(db, owner.id, third.id, wrong, count_claim=True)) is False
    with pytest.raises(InvalidResult, match="The result cannot be saved"):
        save_result(db, owner.id, third.id, third.token, "A.", "a-model", [])
    assert not db.in_transaction()

    calls: list[Callable[[], object]] = [
        lambda: list_progress(db, owner.id),
        lambda: claim_next(db, 100),
        lambda: claimed_text(db, owner.id, third.id, third.token),
        lambda: start_writing(db, owner.id, third.id, third.token),
        lambda: save_result(db, owner.id, third.id, third.token, "A.", "a-model", SOURCES),
        lambda: fail_run(db, owner.id, third.id, third.token, "NO_SOURCES"),
        lambda: return_run(db, owner.id, third.id, third.token, count_claim=False),
    ]
    with failing_statements(db):
        for call in calls:
            with pytest.raises(RuntimeError, match=FAILURE):
                call()
            assert not db.in_transaction()
