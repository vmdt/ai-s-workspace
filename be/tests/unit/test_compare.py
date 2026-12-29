from collections.abc import Callable
from pathlib import Path

import pytest

from app.core import config
from app.worker import compare as comparison
from app.worker.search import PROVIDERS, Pace, Page, SearchBlocked, SearchUnavailable
from app.worker.writer import WRITERS, Draft, WriterBlocked, WriterLimited, WriterRejected
from tests.support.stand_ins import StandInSearch

OPUS = "claude-opus-5-6"
OTHER = "a-new-model"
SEARCH_KEY = "search-key-1f9c2e7b"
AI_KEY = "cc-test-6b1d0a9e"


class Clock:
    now = 0.0

    def __call__(self) -> float:
        return self.now


class Search(StandInSearch):
    """The stand-in, which counts its calls, takes 10 seconds and fails for some keywords."""

    def __init__(self, clock: Clock, failures: dict[str, Exception] | None = None) -> None:
        super().__init__()
        self.clock = clock
        self.failures = failures or {}
        self.queries: list[str] = []

    def search(self, query: str) -> list[Page]:
        self.queries.append(query)
        self.clock.now += 10
        if query in self.failures:
            raise self.failures[query]
        return super().search(query)


class Writer:
    def __init__(
        self,
        model: str,
        clock: Clock,
        seconds: dict[str, float] | None = None,
        failures: dict[str, Exception] | None = None,
        answered_by: str | None = None,
        tokens: tuple[int, int] = (120, 30),
    ) -> None:
        self.model = model
        self.answered_by = answered_by or model
        self.clock = clock
        self.seconds = seconds or {}
        self.failures = failures or {}
        self.tokens = tokens
        self.calls: list[tuple[str, list[Page]]] = []

    def write(self, keyword: str, pages: list[Page]) -> Draft:
        self.calls.append((keyword, pages))
        self.clock.now += self.seconds.get(keyword, 1)
        if keyword in self.failures:
            raise self.failures[keyword]
        return Draft(f"{self.model} defines {keyword}.", [2], self.answered_by, *self.tokens)


def run(
    search: Search,
    writers: dict[str, Writer],
    keywords: list[str],
    pace: Callable[[float], None] = lambda seconds: None,
) -> int:
    return comparison.compare(
        keywords,
        list(writers),
        search,
        writers.__getitem__,
        Pace(1, clock=search.clock, sleep=pace),
        sleep=lambda seconds: None,
        clock=search.clock,
    )


def totals(output: str, model: str) -> list[str]:
    return output.split(f"== Totals for {model}\n")[1].split("\n\n")[0].splitlines()


def test_one_search_per_keyword_and_the_table(
    capsys: pytest.CaptureFixture[str], no_connections: None
) -> None:
    clock = Clock()
    search = Search(clock)
    # With the search's 10 seconds, the first keyword takes 60 and the second 61.
    writers = {
        OPUS: Writer(OPUS, clock, {"one": 50, "two": 51}),
        OTHER: Writer(OTHER, clock),
    }

    assert run(search, writers, ["one", "two"]) == 0

    assert search.queries == ["one", "two"]
    for writer in writers.values():
        assert [keyword for keyword, _ in writer.calls] == ["one", "two"]
    # Both models write from the same pages.
    assert [pages for _, pages in writers[OPUS].calls] == [
        pages for _, pages in writers[OTHER].calls
    ]
    output = capsys.readouterr().out
    assert (
        f"-- {OPUS}\n"
        f"{OPUS} defines one.\n"
        "Sources:\n"
        "  Trang thứ hai <https://two.example.test/page>\n"
        "Time: 60.0 s\n"
        "Tokens: 120 in, 30 out\n"
        "Cost: 0.0011 USD\n"
    ) in output
    assert f"{OTHER} defines two.\n" in output
    assert totals(output, OPUS) == [
        "Median time: 60.5 s",
        "Slowest time: 61.0 s",
        "Total cost of finished definitions: 0.0022 USD",
        "Within 60 s: 1 of 2 (50%)",
    ]
    assert totals(output, OTHER) == [
        "Median time: 11.0 s",
        "Slowest time: 11.0 s",
        "Total cost of finished definitions: unknown",
        "Within 60 s: 2 of 2 (100%)",
    ]


def test_the_price_is_the_requested_models_whatever_name_answered(
    capsys: pytest.CaptureFixture[str],
) -> None:
    clock = Clock()
    # A name with a much lower price.
    writers = {OPUS: Writer(OPUS, clock, answered_by="claude-haiku-5-5")}

    assert run(Search(clock), writers, ["one"]) == 0

    output = capsys.readouterr().out
    assert f"-- {OPUS}\nAnswered by: claude-haiku-5-5\n" in output
    assert "Cost: 0.0011 USD\n" in output
    assert totals(output, OPUS)[2] == "Total cost of finished definitions: 0.0011 USD"


def test_a_model_of_another_maker_has_a_price(capsys: pytest.CaptureFixture[str]) -> None:
    clock = Clock()
    model = "moonshotai/Kimi-K3"

    assert run(Search(clock), {model: Writer(model, clock)}, ["one"]) == 0

    output = capsys.readouterr().out
    assert "Cost: 0.0008 USD\n" in output
    assert "Answered by" not in output


def test_the_price_of_the_default_model(capsys: pytest.CaptureFixture[str]) -> None:
    clock = Clock()
    model = "deepseek/deepseek-v4.1-flash"
    writer = Writer(model, clock, tokens=(1_000_000, 2_000_000))

    assert run(Search(clock), {model: writer}, ["one"]) == 0

    # 0.15 and 0.60 US dollars per million tokens.
    assert "Cost: 1.3500 USD\n" in capsys.readouterr().out


def test_searches_keep_the_pace() -> None:
    clock = Clock()
    search = Search(clock)
    waits: list[float] = []

    comparison.compare(
        ["one", "two"],
        [OPUS],
        search,
        lambda model: Writer(model, clock),
        Pace(0.01, clock=clock, sleep=waits.append),
        clock=clock,
    )

    # 100 seconds apart, of which the first search and writing took 11.
    assert waits == [89]


def test_a_failure_counts_against_the_share(capsys: pytest.CaptureFixture[str]) -> None:
    clock = Clock()
    search = Search(clock, {"no search": SearchUnavailable(503)})
    writers = {OPUS: Writer(OPUS, clock, failures={"no answer": WriterRejected(400)})}

    assert run(search, writers, ["no search", "no answer", "[no-sources]", "fine"]) == 0

    output = capsys.readouterr().out
    assert "Search failed: SearchUnavailable (503)" in output
    assert "Search failed: NoSources" in output
    assert "Failed: WriterRejected (400)" in output
    assert [keyword for keyword, _ in writers[OPUS].calls] == ["no answer", "fine"]
    assert totals(output, OPUS)[-1] == "Within 60 s: 1 of 4 (25%)"


@pytest.mark.parametrize(
    ("error", "tries"),
    [(WriterBlocked(404), 1), (WriterLimited(429), 3)],
    ids=["blocked", "a limit that stays"],
)
def test_a_blocked_model_is_dropped_and_the_others_go_on(
    capsys: pytest.CaptureFixture[str], error: Exception, tries: int
) -> None:
    clock = Clock()
    search = Search(clock)
    writers = {
        OPUS: Writer(OPUS, clock, failures={"one": error}),
        OTHER: Writer(OTHER, clock),
    }

    assert run(search, writers, ["one", "two"]) == 0

    assert [keyword for keyword, _ in writers[OPUS].calls] == ["one"] * tries
    assert [keyword for keyword, _ in writers[OTHER].calls] == ["one", "two"]
    output = capsys.readouterr().out
    assert totals(output, OPUS)[0] == "Median time: none finished"
    assert totals(output, OPUS)[-1] == "Within 60 s: 0 of 2 (0%)"


def test_with_every_model_blocked_nothing_more_is_searched() -> None:
    clock = Clock()
    search = Search(clock)
    writers = {
        model: Writer(model, clock, failures={"one": WriterBlocked(401)}) for model in (OPUS, OTHER)
    }

    assert run(search, writers, ["one", "two"]) == 1

    assert search.queries == ["one"]


def test_a_blocked_search_ends_it(capsys: pytest.CaptureFixture[str]) -> None:
    clock = Clock()
    search = Search(clock, {"one": SearchBlocked(401)})
    writers = {OPUS: Writer(OPUS, clock)}

    assert run(search, writers, ["one", "two"]) == 1

    assert (search.queries, writers[OPUS].calls) == (["one"], [])
    assert "Search failed: SearchBlocked (401)" in capsys.readouterr().err


@pytest.fixture
def environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    # Keeps a developer's be/.env out of these tests. No database listens at this address.
    monkeypatch.setattr(config, "ENV_FILE", tmp_path / ".env")
    for name, value in {
        "DATABASE_URL": "postgres://app:app@db.test:5432/study",
        "ENRICHMENT_ENABLED": "false",
        "SEARCH_PROVIDER": "geekflare",
        "SEARCH_API_KEY": SEARCH_KEY,
        "SEARCH_REQUESTS_PER_SECOND": "10000",
        "SUMMARY_PROVIDER": "commandcode-cli",
        "COMMANDCODE_API_KEY": AI_KEY,
    }.items():
        monkeypatch.setenv(name, value)


@pytest.mark.parametrize("provider", ["commandcode-cli", "commandcode-api"])
def test_the_command(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    environment: None,
    no_connections: None,
    provider: str,
) -> None:
    clock = Clock()
    search = Search(clock)
    keys: list[str] = []

    def make_search(key: str) -> Search:
        keys.append(key)
        return search

    built: list[str] = []

    def make_writer(name: str) -> Callable[[str, str], Writer]:
        def make(key: str, model: str) -> Writer:
            built.append(name)
            keys.append(key)
            return Writer(model, clock)

        return make

    monkeypatch.setitem(PROVIDERS, "geekflare", make_search)
    monkeypatch.setenv("SUMMARY_PROVIDER", provider)
    for name in list(WRITERS):
        monkeypatch.setitem(WRITERS, name, make_writer(name))
    file = tmp_path / "keywords.txt"
    file.write_text("  one \n\ntwo\n", encoding="utf-8")

    status = comparison.main(["--file", str(file), "--models", f"{OPUS}, {OTHER},{OPUS},"])

    assert status == 0
    assert search.queries == ["one", "two"]
    assert keys == [SEARCH_KEY, AI_KEY, AI_KEY]
    assert built == [provider, provider]
    output = capsys.readouterr().out
    assert output.count("== Totals for") == 2
    assert SEARCH_KEY not in output
    assert AI_KEY not in output


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (None, "Cannot read the keyword file: FileNotFoundError\n"),
        (b"\xff\xfe\xfa", "Cannot read the keyword file: UnicodeDecodeError\n"),
        (b" \n\n", "The keyword file is empty.\n"),
    ],
    ids=["missing", "not text", "empty"],
)
def test_the_command_refuses_a_bad_file(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    environment: None,
    content: bytes | None,
    message: str,
) -> None:
    file = tmp_path / "keywords.txt"
    if content is not None:
        file.write_bytes(content)

    assert comparison.main(["--file", str(file), "--models", OPUS]) == 1

    assert capsys.readouterr().err == message


def test_the_command_needs_the_keys(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    environment: None,
) -> None:
    monkeypatch.setenv("COMMANDCODE_API_KEY", "")

    assert comparison.main(["--file", str(tmp_path / "none"), "--models", OPUS]) == 1

    error = capsys.readouterr().err
    assert "COMMANDCODE_API_KEY" in error
    assert SEARCH_KEY not in error


def test_a_search_blocked_later_still_prints_what_was_paid_for(
    capsys: pytest.CaptureFixture[str],
) -> None:
    clock = Clock()
    search = Search(clock, {"two": SearchBlocked(402)})
    writers = {OPUS: Writer(OPUS, clock)}

    assert run(search, writers, ["one", "two", "three"]) == 1

    assert search.queries == ["one", "two"]
    assert [keyword for keyword, _ in writers[OPUS].calls] == ["one"]
    assert totals(capsys.readouterr().out, OPUS) == [
        "Median time: 11.0 s",
        "Slowest time: 11.0 s",
        "Total cost of finished definitions: 0.0011 USD",
        "Within 60 s: 1 of 3 (33%)",
    ]
