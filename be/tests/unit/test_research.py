"""Retries, cleaning and checking. The run's services are replaced, so no database is needed."""

import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field

import pytest
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker

from app.db.session import Session
from app.services.enrichment import NewSource, RunError
from app.services.enrichment_queue import ClaimedRun
from app.worker import research
from app.worker.research import NoSources, Researcher, clean_pages, find_pages, write_summary
from app.worker.search import (
    Pace,
    Page,
    SearchBlocked,
    SearchRejected,
    SearchUnavailable,
    ServiceError,
    Stopped,
)
from app.worker.writer import (
    CommandCodeWriter,
    Draft,
    WriterBlocked,
    WriterLimited,
    WriterRefused,
    WriterRejected,
    WriterUnavailable,
)
from tests.support.services import MODEL, LocalServer, error_answer, serving

KEYWORD = "osmosis"
PAGES = [
    Page("One", "https://one.example.test/a", "Text one."),
    Page("Two", "https://two.example.test/b", "Text two."),
]


def draft(definition: str = "Một định nghĩa.", numbers: list[int] | None = None) -> Draft:
    return Draft(definition, [1] if numbers is None else numbers, "a-model", 1, 1)


class Search:
    """Gives out its results in order, and the last one again and again. An error is raised."""

    def __init__(self, *results: list[Page] | Exception) -> None:
        self.results = list(results) or [PAGES]
        self.queries: list[str] = []

    def search(self, query: str) -> list[Page]:
        self.queries.append(query)
        result = self.results.pop(0) if len(self.results) > 1 else self.results[0]
        if isinstance(result, Exception):
            raise result
        return result


class Writer:
    def __init__(self, *results: Draft | Exception) -> None:
        self.results = list(results) or [draft()]
        self.calls: list[tuple[str, list[Page]]] = []

    def write(self, keyword: str, pages: list[Page]) -> Draft:
        self.calls.append((keyword, pages))
        result = self.results.pop(0) if len(self.results) > 1 else self.results[0]
        if isinstance(result, Exception):
            raise result
        return result


@dataclass
class Store:
    """In place of the services that read and change a run."""

    keyword: str | None = KEYWORD
    may_write: bool = True
    saves: bool | Exception = True
    failed: list[RunError] = field(default_factory=list)
    saved: list[tuple[str, list[NewSource]]] = field(default_factory=list)

    def claimed_text(self, *args: object) -> str | None:
        return self.keyword

    def start_writing(self, *args: object) -> bool:
        return self.may_write

    def fail_run(
        self, db: object, user_id: object, run_id: object, token: object, error: RunError
    ) -> bool:
        self.failed.append(error)
        return True

    def save_result(
        self,
        db: object,
        user_id: object,
        run_id: object,
        token: object,
        definition: str,
        model: str,
        sources: list[NewSource],
    ) -> bool:
        if isinstance(self.saves, Exception):
            raise self.saves
        self.saved.append((definition, sources))
        return self.saves


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> Store:
    store = Store()
    for name in ("claimed_text", "start_writing", "fail_run", "save_result"):
        monkeypatch.setattr(research, name, getattr(store, name))
    return store


class CountingPace(Pace):
    def __init__(self) -> None:
        super().__init__(1)
        self.turns = 0

    def wait(self) -> None:
        self.turns += 1


def claimed_run() -> ClaimedRun:
    return ClaimedRun(uuid.uuid4(), uuid.uuid4(), uuid.uuid4())


def researcher(
    search: Search,
    writer: Writer,
    sleep: Callable[[float], bool | None] = lambda seconds: False,
    pace: Pace | None = None,
) -> Researcher:
    # Bound to nothing: the replaced services never use their session.
    return Researcher(
        sessionmaker(class_=Session), search, writer, pace or CountingPace(), sleep=sleep
    )


@pytest.mark.parametrize(
    ("search", "writer", "code", "searches", "writes"),
    [
        (Search(SearchUnavailable(503)), Writer(), "SEARCH_UNAVAILABLE", 3, 0),
        (Search(), Writer(WriterUnavailable(529)), "AI_UNAVAILABLE", 1, 3),
        (Search(), Writer(draft("")), "AI_UNAVAILABLE", 1, 3),
        (Search(), Writer(draft("a" * 1_001)), "AI_UNAVAILABLE", 1, 3),
    ],
    ids=["search", "writing", "an empty definition", "a definition that is too long"],
)
def test_three_tries_then_the_code(
    store: Store, search: Search, writer: Writer, code: str, searches: int, writes: int
) -> None:
    waits: list[float] = []

    outcome = researcher(search, writer, waits.append).run(claimed_run())

    assert outcome == "unavailable"
    assert store.failed == [code]
    assert store.saved == []
    assert waits == [5, 15]
    assert (len(search.queries), len(writer.calls)) == (searches, writes)


def test_a_third_try_can_succeed(store: Store) -> None:
    search = Search(SearchUnavailable(429), SearchUnavailable(429), PAGES)
    writer = Writer(WriterUnavailable(529), WriterUnavailable(529), draft())
    waits: list[float] = []
    pace = CountingPace()

    outcome = researcher(search, writer, waits.append, pace).run(claimed_run())

    assert outcome == "finished"
    assert (len(store.saved), store.failed) == (1, [])
    assert waits == [5, 15, 5, 15]
    # A writing error causes no second search, and every search waits for its turn.
    assert (len(search.queries), pace.turns) == (3, 3)


@pytest.mark.parametrize(
    ("error", "outcome", "failed"),
    [
        (SearchBlocked(401), "blocked", []),
        (WriterBlocked(401), "blocked", []),
        (SearchRejected(400), "finished", ["REQUEST_REJECTED"]),
        (WriterRejected(400), "finished", ["REQUEST_REJECTED"]),
        (WriterRefused("refusal"), "finished", ["AI_REFUSED"]),
    ],
    ids=["search blocked", "writing blocked", "search rejected", "writing rejected", "refused"],
)
def test_what_is_not_retried(
    store: Store, error: ServiceError, outcome: str, failed: list[str]
) -> None:
    in_search = isinstance(error, SearchBlocked | SearchRejected)
    search = Search(error) if in_search else Search()
    writer = Writer() if in_search else Writer(error)
    waits: list[float] = []

    assert researcher(search, writer, waits.append).run(claimed_run()) == outcome

    assert store.failed == failed
    assert store.saved == []
    assert waits == []
    assert (len(search.queries), len(writer.calls)) == (1, 0 if in_search else 1)


@pytest.mark.parametrize("step", ["search", "writing"])
def test_stopping_during_a_retry_wait(store: Store, step: str) -> None:
    search = Search(SearchUnavailable(503)) if step == "search" else Search()
    writer = Writer(WriterUnavailable(503))

    with pytest.raises(Stopped):
        researcher(search, writer, lambda seconds: True).run(claimed_run())

    assert (store.failed, store.saved) == ([], [])
    assert len(search.queries) == 1
    assert len(writer.calls) == (0 if step == "search" else 1)


def test_pages_are_kept_only_while_writing_is_blocked(store: Store) -> None:
    search = Search()
    writer = Writer(WriterBlocked(401), WriterBlocked(401), draft())
    one = researcher(search, writer)
    claimed = claimed_run()

    assert [one.run(claimed), one.run(claimed), one.run(claimed)] == [
        "blocked",
        "blocked",
        "finished",
    ]
    assert len(search.queries) == 1
    assert [pages for _, pages in writer.calls] == [PAGES, PAGES, PAGES]

    # Saved, so nothing is remembered.
    one.run(claimed)
    assert len(search.queries) == 2


def test_pages_of_one_run_are_not_used_for_another(store: Store) -> None:
    search = Search()
    one = researcher(search, Writer(WriterBlocked(401), draft()))

    one.run(claimed_run())
    one.run(claimed_run())

    assert len(search.queries) == 2


@pytest.mark.parametrize(
    ("keyword", "may_write", "saves", "searches", "writes"),
    [
        (None, True, True, 0, 0),
        (KEYWORD, False, True, 1, 0),
        (KEYWORD, True, False, 1, 1),
    ],
    ids=["before searching", "before writing", "at saving"],
)
def test_a_run_that_is_no_longer_claimed_is_lost(
    store: Store, keyword: str | None, may_write: bool, saves: bool, searches: int, writes: int
) -> None:
    store.keyword, store.may_write, store.saves = keyword, may_write, saves
    search, writer = Search(), Writer()

    assert researcher(search, writer).run(claimed_run()) == "lost"

    assert store.failed == []
    assert (len(search.queries), len(writer.calls)) == (searches, writes)


def test_a_limit_that_stays_blocks_and_keeps_the_pages(store: Store) -> None:
    search = Search()
    limited = WriterLimited(429)
    writer = Writer(limited, limited, limited, draft())
    waits: list[float] = []
    one = researcher(search, writer, waits.append)
    claimed = claimed_run()

    assert one.run(claimed) == "blocked"

    assert waits == [5, 15]
    assert (store.failed, store.saved, len(writer.calls)) == ([], [], 3)
    assert one.run(claimed) == "finished"
    assert len(search.queries) == 1


def test_a_limit_that_passes_is_retried(store: Store) -> None:
    writer = Writer(WriterLimited(429), draft())
    waits: list[float] = []

    assert researcher(Search(), writer, waits.append).run(claimed_run()) == "finished"

    assert waits == [5]
    assert (len(store.saved), store.failed, len(writer.calls)) == (1, [], 2)


def researcher_of(server: LocalServer, sleep: Callable[[float], bool | None]) -> Researcher:
    """A researcher whose writer asks `server`."""
    writer = CommandCodeWriter("cc-test", MODEL, base_url=server.url, timeout=5)
    return Researcher(sessionmaker(class_=Session), Search(), writer, CountingPace(), sleep=sleep)


@pytest.mark.parametrize(
    ("status", "message", "cause"),
    [
        (402, "You have reached the end of your balance.", "402"),
        (429, "You've reached your 5-hour usage limit.", "AccountProblem: usage limit"),
    ],
    ids=["no payment", "a usage limit"],
)
def test_an_account_problem_blocks_and_its_message_is_not_logged(
    store: Store,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    status: int,
    message: str,
    cause: str,
) -> None:
    caplog.set_level(logging.INFO)

    with serving(monkeypatch) as serve:
        server = serve(error_answer(status, message))
        one = researcher_of(server, lambda seconds: pytest.fail("retried"))

        assert one.run(claimed_run()) == "blocked"

    assert f"WriterBlocked, cause {cause}" in caplog.text
    assert "reached" not in caplog.text
    assert (store.failed, len(server.requests)) == ([], 1)


def test_an_unexplained_429_is_logged_as_a_limit(
    store: Store, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)

    with serving(monkeypatch) as serve:
        server = serve(error_answer(429, "Too many requests."))

        assert researcher_of(server, lambda seconds: False).run(claimed_run()) == "blocked"

    assert "WriterLimited, cause 429" in caplog.text
    assert "Too many requests" not in caplog.text
    assert (store.failed, len(server.requests)) == ([], 3)


def test_a_database_error_while_saving_is_logged_by_type_only(
    store: Store, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    store.saves = SQLAlchemyError("values of a secret row")
    writer = Writer()

    assert researcher(Search(), writer).run(claimed_run()) == "lost"

    assert "not saved, SQLAlchemyError" in caplog.text
    assert "secret" not in caplog.text
    assert (len(writer.calls), store.failed) == (1, [])


@pytest.mark.parametrize(
    "found",
    [[], [Page("No text", "https://example.test/a", " \x00 ")]],
    ids=["no result", "no usable page"],
)
def test_nothing_found_fails_without_a_retry(store: Store, found: list[Page]) -> None:
    search, writer = Search(found), Writer()
    waits: list[float] = []

    assert researcher(search, writer, waits.append).run(claimed_run()) == "finished"

    assert store.failed == ["NO_SOURCES"]
    assert (len(search.queries), writer.calls, waits) == (1, [], [])
    with pytest.raises(NoSources):
        find_pages(Search(found), CountingPace(), waits.append, KEYWORD, "Test")


def test_unstorable_characters_are_removed_and_an_empty_title_is_the_host() -> None:
    pages = clean_pages(
        [
            Page("A\x00 ti\ud800tle", "https://one.example.test/a\x00", "Te\x00xt\udfff."),
            Page("", "https://two.example.test/b", "Text."),
            Page(" \x00\ud800 ", "https://Three.Example.test:8443/c", "Text."),
        ]
    )

    assert pages == [
        Page("A title", "https://one.example.test/a", "Text."),
        Page("two.example.test", "https://two.example.test/b", "Text."),
        Page("three.example.test", "https://Three.Example.test:8443/c", "Text."),
    ]


@pytest.mark.parametrize(
    "url",
    [
        "javascript:alert(1)",
        "javascript://example.test/%0Aalert(1)",
        "data:text/html,x",
        "ftp://example.test/a",
        "file:///etc/passwd",
        "//example.test/a",
        "example.test/a",
        "https://",
        "http:///path",
        "https://:443/a",
        "http://[",
        "https://exa\nmple.test/a",
        "https://example.test/" + "a" * 2_028,
        "",
    ],
)
def test_an_address_that_cannot_be_a_link_is_dropped(url: str) -> None:
    assert clean_pages([Page("A page", url, "Text.")]) == []


@pytest.mark.parametrize(
    ("url", "kept"),
    [
        ("HTTPS://Example.test/A", "https://Example.test/A"),
        ("Http://example.test", "http://example.test"),
        ("  https://example.test/a  ", "https://example.test/a"),
        ("https://example.test/" + "a" * 2_027, "https://example.test/" + "a" * 2_027),
    ],
    ids=["an uppercase scheme", "a mixed scheme", "spaces around", "2,048 characters"],
)
def test_the_scheme_is_written_in_lowercase(url: str, kept: str) -> None:
    [page] = clean_pages([Page("A page", url, "Text.")])

    assert page.url == kept


def test_a_title_is_cut_to_300_characters() -> None:
    [page] = clean_pages([Page("a" * 300 + "b", "https://example.test", "Text.")])

    assert page.title == "a" * 300


@pytest.mark.parametrize(
    ("numbers", "kept"),
    [([2, 9, 2], [2]), ([2, 1, 2, 1], [2, 1]), ([0, -1, 3, 1], [1])],
)
def test_each_known_source_is_kept_once_in_order(numbers: list[int], kept: list[int]) -> None:
    summary = write_summary(
        Writer(draft(numbers=numbers)), lambda seconds: False, KEYWORD, PAGES, "Test"
    )

    assert summary.sources == [NewSource(PAGES[n - 1].title, PAGES[n - 1].url) for n in kept]


@pytest.mark.parametrize("numbers", [[], [0, 3, -1]], ids=["none", "only unknown"])
def test_a_definition_without_a_source_is_not_saved(store: Store, numbers: list[int]) -> None:
    writer = Writer(draft(numbers=numbers))

    assert researcher(Search(), writer).run(claimed_run()) == "finished"

    assert (store.failed, store.saved) == (["NO_SOURCES"], [])
    assert len(writer.calls) == 1


@pytest.mark.parametrize(
    ("written", "saved"),
    [
        ("a" * 1_000, "a" * 1_000),
        ("  " + "a" * 1_000 + "\n", "a" * 1_000),
        ("Một\x00 câu\ud800.", "Một câu."),
    ],
    ids=["1,000 characters", "spaces around", "unstorable characters"],
)
def test_a_definition_is_cleaned_and_saved(store: Store, written: str, saved: str) -> None:
    assert researcher(Search(), Writer(draft(written))).run(claimed_run()) == "finished"

    assert [definition for definition, _ in store.saved] == [saved]


@pytest.mark.parametrize("written", ["a" * 1_001, "", "  \n ", "\x00\ud800"])
def test_an_invalid_definition_counts_as_unavailable(written: str) -> None:
    writer = Writer(draft(written))

    with pytest.raises(WriterUnavailable):
        write_summary(writer, lambda seconds: False, KEYWORD, PAGES, "Test")

    assert len(writer.calls) == 3


@pytest.mark.parametrize(
    "url",
    [
        "https://x y/",
        "https://\\evil",
        'https://a"b/',
        "https://x:99999/",
        "https://x:abc/",
        "https:// /p",
    ],
)
def test_an_address_with_a_malformed_host_or_port_is_dropped(url: str) -> None:
    assert clean_pages([Page("A page", url, "Text.")]) == []


@pytest.mark.parametrize(
    "url",
    [
        "https://vi.wikipedia.org/wiki/A",
        "https://xn--bcher-kva.example/",
        "https://b\u00fccher.example/",
        "http://[::1]:8080/x",
        "https://a_b.example.com/",
        "https://user@example.com/",
        "https://example.com:443/",
    ],
)
def test_an_unusual_but_valid_address_stays(url: str) -> None:
    assert clean_pages([Page("A page", url, "Text.")]) == [Page("A page", url, "Text.")]
