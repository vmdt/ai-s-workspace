"""The tests every search adapter passes, and what all of them share."""

import threading
from collections.abc import Callable, Iterator
from dataclasses import dataclass

import pytest

from app.worker.geekflare import GeekflareSearch
from app.worker.search import (
    PROVIDERS,
    Pace,
    Page,
    SearchProvider,
    ServiceError,
    Stopped,
    call_within,
)
from tests.support.services import (
    Answer,
    Received,
    Serve,
    assert_hides,
    search_answer,
    serving,
)
from tests.support.stand_ins import StandInSearch

KEY = "search-key-1f9c2e7b"


@dataclass
class Adapter:
    search: SearchProvider
    query: str
    found: list[Page]
    query_without_result: str
    # Searches that must raise, each with the query to use.
    failing: list[tuple[SearchProvider, str]]


def geekflare(serve: Serve) -> Adapter:
    failures = {
        "blocked": Answer(401, KEY.encode()),
        "unavailable": Answer(503, KEY.encode()),
        "rejected": Answer(400, KEY.encode()),
        "unreadable": Answer(200, f"{{{KEY}".encode()),
        "dropped": Answer(drop=True),
    }

    def respond(request: Received) -> Answer:
        query = request.json()["query"]
        if query == "nothing":
            return search_answer()
        if query in failures:
            return failures[query]
        return search_answer(
            {"title": "First", "url": "https://one.example.test/a", "content": "Text one."},
            {"title": "Second", "url": "https://two.example.test/b", "content": "Text two."},
            {"title": "Third", "url": "https://three.example.test/c", "snippet": "Text three."},
        )

    search = GeekflareSearch(KEY, base_url=serve(respond).url, timeout=5)
    closed = serve(Answer())
    closed.close()
    nobody_listens = GeekflareSearch(KEY, base_url=closed.url, timeout=5)
    return Adapter(
        search=search,
        query="osmosis",
        found=[
            Page("First", "https://one.example.test/a", "Text one."),
            Page("Second", "https://two.example.test/b", "Text two."),
            Page("Third", "https://three.example.test/c", "Text three."),
        ],
        query_without_result="nothing",
        failing=[*((search, query) for query in failures), (nobody_listens, "osmosis")],
    )


def stand_in(serve: Serve) -> Adapter:
    return Adapter(
        search=StandInSearch(),
        query="osmosis",
        found=[
            Page("Trang thứ nhất", "https://one.example.test/page", "Nội dung một."),
            Page("Trang thứ hai", "https://two.example.test/page", "Nội dung hai."),
        ],
        query_without_result="osmosis [no-sources]",
        failing=[],
    )


@pytest.fixture
def serve(monkeypatch: pytest.MonkeyPatch) -> Iterator[Serve]:
    with serving(monkeypatch) as start:
        yield start


@pytest.fixture(params=[geekflare, stand_in])
def adapter(request: pytest.FixtureRequest, serve: Serve) -> Adapter:
    build: Callable[[Serve], Adapter] = request.param
    return build(serve)


def test_pages_come_in_order_with_title_address_and_text(adapter: Adapter) -> None:
    assert adapter.search.search(adapter.query) == adapter.found


def test_no_result_is_an_empty_list(adapter: Adapter) -> None:
    assert adapter.search.search(adapter.query_without_result) == []


def test_the_key_is_in_no_exception_or_repr(adapter: Adapter) -> None:
    assert KEY not in repr(adapter.search)
    for search, query in adapter.failing:
        with pytest.raises(ServiceError) as raised:
            search.search(query)
        assert_hides(raised.value, KEY)


def test_a_page_shows_none_of_its_content_in_its_repr() -> None:
    page = Page("title-secret", "https://example.test/address-secret", "text-secret")

    assert "secret" not in repr(page)
    assert "secret" not in repr([page])


def test_the_known_providers() -> None:
    assert list(PROVIDERS) == ["geekflare"]
    assert isinstance(PROVIDERS["geekflare"](KEY), GeekflareSearch)


class SlowToAdd(float):
    """A time that takes a moment to add to, so that threads without a lock overlap."""

    def __add__(self, other: float) -> float:
        threading.Event().wait(0.02)
        return float.__add__(self, other)


def test_three_threads_leave_a_second_apart() -> None:
    waited = threading.local()
    departures: list[float] = []
    start = threading.Barrier(3, timeout=5)

    def sleep(seconds: float) -> None:
        waited.seconds = seconds

    pace = Pace(1, clock=lambda: SlowToAdd(0), sleep=sleep)

    def leave() -> None:
        waited.seconds = 0.0
        start.wait()
        pace.wait()
        departures.append(waited.seconds)

    threads = [threading.Thread(target=leave, daemon=True) for _ in range(3)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(5)

    assert sorted(departures) == [0, 1, 2]


def test_the_pace_follows_the_rate_and_saves_nothing_up() -> None:
    now = 0.0
    sleeps: list[float] = []
    pace = Pace(4, clock=lambda: now, sleep=sleeps.append)

    pace.wait()
    pace.wait()
    assert sleeps == [0.25]

    now = 100.0
    pace.wait()
    assert sleeps == [0.25]
    pace.wait()
    assert sleeps == [0.25, 0.25]


def test_stopping_ends_the_wait_for_a_turn() -> None:
    pace = Pace(1, clock=lambda: 0.0, sleep=lambda seconds: True)
    pace.wait()

    with pytest.raises(Stopped):
        pace.wait()


def test_a_call_that_takes_too_long_is_left_behind() -> None:
    release = threading.Event()
    try:
        with pytest.raises(TimeoutError):
            call_within(0.05, lambda: release.wait(5))
    finally:
        release.set()

    assert call_within(5, lambda: "answer") == "answer"
    with pytest.raises(KeyError):
        call_within(5, lambda: dict[str, str]()["missing"])
