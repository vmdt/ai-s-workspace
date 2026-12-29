"""The worker's loop with the test database. Waits run on a fake clock.

`Worker.run` is called in the test's thread, so its waits are where a test looks and reacts.
"""

import json
import logging
import os
import signal
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Callable, Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import psycopg
import pytest
from sqlalchemy import Engine, event, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import QueuePool

from app.core.config import Settings
from app.db.models import EnrichmentRun, Keyword, Source, Summary
from app.db.session import Session, make_engine, make_session_factory
from app.services import enrichment
from app.services.enrichment_queue import ClaimedRun, claim_next
from app.worker import __main__ as worker_main
from app.worker import loop, research
from app.worker.geekflare import GeekflareSearch
from app.worker.loop import Worker
from app.worker.research import Outcome, Researcher
from app.worker.search import (
    Pace,
    Page,
    SearchBlocked,
    SearchProvider,
    SearchRejected,
    SearchUnavailable,
)
from app.worker.writer import (
    CommandCodeWriter,
    Draft,
    Writer,
    WriterBlocked,
    WriterLimited,
)
from tests.conftest import APP_URL, Account, make_account
from tests.integration.enrichment_support import queue, row
from tests.integration.label_support import CREATED_AT, table
from tests.integration.test_enrichment import QUEUED, client_with_enrichment
from tests.integration.test_keywords import post_keyword, sign_in_as
from tests.support.services import (
    Answer,
    Received,
    definition_answer,
    error_answer,
    json_answer,
    message_answer,
    search_answer,
    serving,
)

BE_DIR = Path(__file__).resolve().parents[2]
# Real seconds: no wait of a test is longer than this, so nothing can hang.
LIMIT = 10.0


class Clock:
    now = 0.0

    def __call__(self) -> float:
        return self.now


def pause(seconds: float = 0.001) -> None:
    threading.Event().wait(seconds)


class FakeStop(threading.Event):
    """The stop event. A wait of the loop moves the fake clock and asks `done`.

    A wait of a run, before a retry or for its turn, returns at once.
    """

    def __init__(self, clock: Clock) -> None:
        super().__init__()
        self.clock = clock
        self.waits: list[float] = []
        self.run_waits: list[float] = []
        self.done: Callable[[], bool] = lambda: False
        self.timed_out = False
        self._loop_thread = threading.current_thread()
        self._deadline = time.monotonic() + LIMIT

    def wait(self, timeout: float | None = None) -> bool:
        assert timeout is not None
        if threading.current_thread() is not self._loop_thread:
            self.run_waits.append(timeout)
            return self.is_set()
        self.waits.append(timeout)
        self.clock.now += timeout
        if not self.is_set():
            if self.done():
                self.set()
            elif time.monotonic() > self._deadline:
                self.timed_out = True
                self.set()
        return super().wait(0.0001)

    def let_the_loop_go_round(self, times: int) -> None:
        """For a run to stay open while the loop could start others."""
        target = len(self.waits) + times
        deadline = time.monotonic() + 5
        while len(self.waits) < target and not self.is_set() and time.monotonic() < deadline:
            pause()


class Gauge:
    """How many are inside at once."""

    def __init__(self) -> None:
        self.now = 0
        self.most = 0
        self._lock = threading.Lock()

    def __enter__(self) -> None:
        with self._lock:
            self.now += 1
            self.most = max(self.most, self.now)

    def __exit__(self, *error: object) -> None:
        with self._lock:
            self.now -= 1


class Search:
    def __init__(self, act: Callable[[str], list[Page]] | None = None) -> None:
        self.act = act or pages_for
        self.queries: list[str] = []

    def search(self, query: str) -> list[Page]:
        self.queries.append(query)
        return self.act(query)


class Writes:
    def __init__(self, act: Callable[[str, list[Page]], Draft] | None = None) -> None:
        self.act = act or draft_for
        self.keywords: list[str] = []

    def write(self, keyword: str, pages: list[Page]) -> Draft:
        self.keywords.append(keyword)
        return self.act(keyword, pages)


def pages_for(query: str) -> list[Page]:
    """Pages that name the keyword, so that a mix-up between runs shows."""
    return [Page(f"About {query}", f"https://example.test/{query}", f"Text about {query}.")]


def draft_for(keyword: str, pages: list[Page]) -> Draft:
    return Draft(f"Definition of {keyword}.", [1], "a-model", 1, 1)


class Watched:
    """A researcher that counts the runs open at once."""

    def __init__(self, researcher: Researcher) -> None:
        self.researcher = researcher
        self.gauge = Gauge()

    def run(self, claimed: ClaimedRun) -> Outcome:
        with self.gauge:
            return self.researcher.run(claimed)


class Harness:
    def __init__(self, engine: Engine, db: Session) -> None:
        self.engine = engine
        self.db = db
        self.factory: sessionmaker[Session] = make_session_factory(engine)
        self.clock = Clock()
        self.stop = FakeStop(self.clock)
        # Set at the end of a test, so that no thread stays blocked on one.
        self.gates: list[threading.Event] = []

    def gate(self) -> threading.Event:
        self.gates.append(threading.Event())
        return self.gates[-1]

    def worker(
        self,
        search: SearchProvider,
        writer: Writer,
        daily_limit: int = 100,
        stop_seconds: float = 5,
        max_open_runs: int = loop.MAX_OPEN_RUNS,
    ) -> tuple[Worker, Watched]:
        pace = Pace(1, clock=self.clock, sleep=lambda seconds: self.stop.is_set())
        watched = Watched(Researcher(self.factory, search, writer, pace, sleep=self.stop.wait))
        worker = Worker(
            self.factory,
            watched,
            daily_limit,
            self.clock,
            stop_seconds=stop_seconds,
            max_open_runs=max_open_runs,
        )
        return worker, watched

    def work_until(
        self,
        done: Callable[[], bool],
        search: SearchProvider,
        writer: Writer,
        daily_limit: int = 100,
    ) -> Watched:
        worker, watched = self.worker(search, writer, daily_limit)
        self.stop.done = done
        worker.run(self.stop)
        assert not self.stop.timed_out, "the worker did not get there in time"
        return watched

    def runs(self) -> dict[uuid.UUID, dict[str, Any]]:
        return {stored["id"]: stored for stored in table(self.db, EnrichmentRun)}

    def finished(self, count: int) -> Callable[[], bool]:
        def done() -> bool:
            states = [stored["state"] for stored in self.runs().values()]
            return sum(state in ("succeeded", "failed") for state in states) >= count

        return done

    def queue(self, owner: Account, *keywords: str) -> list[uuid.UUID]:
        """Queue one run for each keyword, in this order."""
        start = len(self.runs())
        return [
            queue(self.db, owner, keyword, CREATED_AT + timedelta(minutes=start + number))[1]
            for number, keyword in enumerate(keywords)
        ]


@pytest.fixture
def harness(settings: Settings, db: Session) -> Iterator[Harness]:
    engine = make_engine(f"{settings.database_url}?application_name=worker-under-test")
    harness = Harness(engine, db)
    try:
        yield harness
    finally:
        harness.stop.set()
        for gate in harness.gates:
            gate.set()
        engine.dispose()


def wait_until(condition: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 5
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        pause()


def outcome_of(stored: dict[str, Any]) -> tuple[str, str | None, int]:
    return stored["state"], stored["error_code"], stored["claims"]


def test_twenty_keywords(harness: Harness) -> None:
    a = make_account(harness.db, "a@example.test")
    b = make_account(harness.db, "b@example.test")
    keywords = [f"keyword-{number:02}" for number in range(20)]
    owners = {keyword: (a, b)[number % 2] for number, keyword in enumerate(keywords)}
    run_ids = {keyword: harness.queue(owners[keyword], keyword)[0] for keyword in keywords}
    failing = "keyword-07"

    def search(query: str) -> list[Page]:
        # Stays open while the loop goes round, so that a sixth run would have its chance.
        harness.stop.let_the_loop_go_round(3)
        if query == failing:
            raise SearchUnavailable(503)
        return pages_for(query)

    service = Search(search)
    watched = harness.work_until(harness.finished(20), service, Writes())

    assert watched.gauge.most == 5
    assert service.queries.count(failing) == 3
    runs = harness.runs()
    stored_keywords = {stored["id"]: stored for stored in table(harness.db, Keyword)}
    summaries = {stored["run_id"]: stored for stored in table(harness.db, Summary)}
    sources = table(harness.db, Source)
    assert (len(summaries), len(sources)) == (19, 19)
    # Each result is its own keyword's, stored under its own account.
    for keyword, run_id in run_ids.items():
        run = runs[run_id]
        owner = owners[keyword].id
        saved = stored_keywords[run["keyword_id"]]
        assert (run["user_id"], saved["user_id"], saved["text"]) == (owner, owner, keyword)
        if keyword == failing:
            assert outcome_of(run) == ("failed", "SEARCH_UNAVAILABLE", 1)
            assert run_id not in summaries
            assert saved["current_summary_id"] is None
            continue
        assert outcome_of(run) == ("succeeded", None, 1)
        summary = summaries[run_id]
        assert (summary["user_id"], summary["keyword_id"]) == (owner, run["keyword_id"])
        assert summary["definition"] == f"Definition of {keyword}."
        assert saved["current_summary_id"] == summary["id"]
        [source] = [found for found in sources if found["summary_id"] == summary["id"]]
        assert (source["user_id"], source["url"]) == (owner, f"https://example.test/{keyword}")


def test_no_more_runs_are_open_than_the_limit(harness: Harness) -> None:
    owner = make_account(harness.db)
    harness.queue(owner, *(f"keyword {number}" for number in range(6)))

    def search(query: str) -> list[Page]:
        # Stays open while the loop goes round, so that a third run would have its chance.
        harness.stop.let_the_loop_go_round(3)
        return pages_for(query)

    worker, watched = harness.worker(Search(search), Writes(), max_open_runs=2)
    harness.stop.done = harness.finished(6)

    worker.run(harness.stop)

    assert not harness.stop.timed_out
    assert watched.gauge.most == 2
    assert [outcome_of(stored) for stored in harness.runs().values()] == [
        ("succeeded", None, 1)
    ] * 6


@pytest.mark.parametrize("blocked_at", ["searching", "writing"])
def test_a_blocked_service(
    harness: Harness,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    blocked_at: str,
) -> None:
    caplog.set_level(logging.INFO)
    owner = make_account(harness.db)
    keywords = [f"keyword-{number:02}" for number in range(12)]
    run_ids = harness.queue(owner, *keywords)
    lock = threading.Lock()
    # The first five runs, and the five after the pause, must all be open at the same time.
    first_five = threading.Barrier(5, timeout=5)
    five_again = threading.Barrier(5, timeout=5)
    calls = 0
    blocked: list[float] = []
    claims: list[tuple[float, uuid.UUID | None]] = []
    claims_during_a_trial: list[int] = []
    during_the_pause: list[dict[uuid.UUID, dict[str, Any]]] = []

    def claimed_count() -> int:
        return sum(run_id is not None for _, run_id in claims)

    def recording(db: Session, daily_limit: int) -> ClaimedRun | None:
        claimed = claim_next(db, daily_limit)
        claims.append((harness.clock.now, None if claimed is None else claimed.id))
        return claimed

    monkeypatch.setattr(loop, "claim_next", recording)

    def service() -> None:
        """Refuses the first six calls: five runs and the first trial."""
        nonlocal calls
        with lock:
            calls += 1
            call = calls
        if call <= 5:
            first_five.wait()
        elif call <= 7:
            # A trial. It stays open long enough for the loop to start another, if it would.
            harness.stop.let_the_loop_go_round(20)
            claims_during_a_trial.append(claimed_count())
        elif call <= 12:
            five_again.wait()
        if call <= 6:
            blocked.append(harness.clock.now)
            raise SearchBlocked(401) if blocked_at == "searching" else WriterBlocked(401)

    def search(query: str) -> list[Page]:
        if blocked_at == "searching":
            service()
        return pages_for(query)

    def write(keyword: str, pages: list[Page]) -> Draft:
        if blocked_at == "writing":
            service()
        return draft_for(keyword, pages)

    all_finished = harness.finished(12)

    def all_queued() -> bool:
        return all(stored["state"] == "queued" for stored in harness.runs().values())

    def done() -> bool:
        if harness.clock.now > 800 and not during_the_pause:
            # Late in the pause on the fake clock, but the runs may still be on their way back.
            wait_until(all_queued)
            during_the_pause.append(harness.runs())
        return harness.clock.now > 1_800 and all_finished()

    searches, writer = Search(search), Writes(write)
    watched = harness.work_until(done, searches, writer)

    # Queued again in place, with the claim given back.
    [paused] = during_the_pause
    for run_id in run_ids:
        stored = paused[run_id]
        assert outcome_of(stored) == ("queued", None, 0)
        assert (stored["claim_token"], stored["claimed_until"], stored["step"]) == (None,) * 3
    assert [paused[run_id]["created_at"] for run_id in run_ids] == [
        CREATED_AT + timedelta(minutes=number) for number in range(12)
    ]
    times = [at for at, run_id in claims if run_id is not None]
    claimed = [run_id for _, run_id in claims if run_id is not None]
    assert sorted(claimed[:5]) == sorted(run_ids[:5])
    assert claimed[5:7] == [run_ids[0], run_ids[0]]
    # One run alone after 15 minutes, and again after 15 more.
    assert claims_during_a_trial == [6, 7]
    first_pause_ends = max(blocked[:5]) + 900
    second_pause_ends = blocked[5] + 900
    assert first_pause_ends <= times[5] < first_pause_ends + 300
    assert second_pause_ends <= times[6] < second_pause_ends + 300
    # The queue is not even read during a pause.
    for at, _ in claims:
        assert not max(blocked[:5]) < at < first_pause_ends
        assert not blocked[5] < at < second_pause_ends
    assert watched.gauge.most == 5
    assert not five_again.broken
    assert [outcome_of(stored) for stored in harness.runs().values()] == [
        ("succeeded", None, 1)
    ] * 12
    assert "No new runs for 15 minutes" in caplog.messages
    if blocked_at == "writing":
        # The pages of a returned run are remembered.
        assert sorted(searches.queries) == keywords
    else:
        assert sorted(set(searches.queries)) == keywords
        assert len(searches.queries) == 18


def test_a_limit_that_stays_returns_the_run_and_pauses(
    harness: Harness, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    owner = make_account(harness.db)
    [run_id] = harness.queue(owner, "osmosis")
    tries: list[float] = []
    during_the_pause: list[dict[str, Any]] = []

    def write(keyword: str, pages: list[Page]) -> Draft:
        tries.append(harness.clock.now)
        # The first run uses up its three tries.
        if len(tries) <= 3:
            raise WriterLimited(429)
        return draft_for(keyword, pages)

    finished = harness.finished(1)

    def done() -> bool:
        if harness.clock.now > 800 and not during_the_pause:
            wait_until(lambda: harness.runs()[run_id]["state"] == "queued")
            during_the_pause.append(harness.runs()[run_id])
        return harness.clock.now > 900 and finished()

    service = Search()
    harness.work_until(done, service, Writes(write))

    [paused] = during_the_pause
    assert outcome_of(paused) == ("queued", None, 0)
    assert paused["claim_token"] is None
    assert "No new runs for 15 minutes" in caplog.messages
    assert len(tries) == 4
    assert tries[3] >= tries[2] + 900
    assert outcome_of(harness.runs()[run_id]) == ("succeeded", None, 1)
    assert service.queries == ["osmosis"]


def test_a_run_from_before_the_pause_does_not_end_it(harness: Harness) -> None:
    owner = make_account(harness.db)
    harness.queue(owner, "slow", "blocked")
    blocked: list[float] = []
    tries: list[float] = []

    def search(query: str) -> list[Page]:
        if query == "slow":
            # Finishes during the pause that the other run causes.
            wait_until(lambda: bool(blocked))
            harness.stop.let_the_loop_go_round(5)
        else:
            tries.append(harness.clock.now)
            if not blocked:
                blocked.append(harness.clock.now)
                raise SearchBlocked(402)
        return pages_for(query)

    both_finished = harness.finished(2)
    # The runs are only read once the pause is over, which keeps the many waits before it quick.
    harness.work_until(
        lambda: harness.clock.now > 900 and both_finished(), Search(search), Writes()
    )

    assert len(tries) == 2
    assert tries[1] >= blocked[0] + 900


def test_a_rejected_keyword(harness: Harness) -> None:
    owner = make_account(harness.db)
    rejected, accepted, over_the_limit = harness.queue(owner, "bad", "good", "later")

    def search(query: str) -> list[Page]:
        if query == "bad":
            raise SearchRejected(400)
        return pages_for(query)

    service = Search(search)
    harness.work_until(harness.finished(2), service, Writes(), daily_limit=2)

    runs = harness.runs()
    assert outcome_of(runs[rejected]) == ("failed", "REQUEST_REJECTED", 1)
    assert outcome_of(runs[accepted]) == ("succeeded", None, 1)
    assert outcome_of(runs[over_the_limit]) == ("queued", None, 0)
    assert sorted(service.queries) == ["bad", "good"]
    assert harness.clock.now < 900


def test_unstorable_text_still_succeeds(harness: Harness) -> None:
    owner = make_account(harness.db)
    [run_id] = harness.queue(owner, "osmosis")

    def search(query: str) -> list[Page]:
        return [Page("\x00\ud800", "HTTPS://Example.test/a", "Te\x00xt.")]

    def write(keyword: str, pages: list[Page]) -> Draft:
        return Draft("Một\x00 câu\ud800.", [1], "a-model", 1, 1)

    harness.work_until(harness.finished(1), Search(search), Writes(write))

    assert outcome_of(harness.runs()[run_id]) == ("succeeded", None, 1)
    [summary] = table(harness.db, Summary)
    [source] = table(harness.db, Source)
    assert summary["definition"] == "Một câu."
    assert (source["title"], source["url"]) == ("example.test", "https://Example.test/a")


def test_no_transaction_while_waiting(harness: Harness) -> None:
    owner = make_account(harness.db)
    harness.queue(owner, "first", "second")
    seen: list[tuple[str, int]] = []
    clock = Clock()

    def look(place: str) -> None:
        pool = harness.engine.pool
        assert isinstance(pool, QueuePool)
        seen.append((place, pool.checkedout()))

    def search(query: str) -> list[Page]:
        look("search")
        if [place for place, _ in seen] == ["search"]:
            raise SearchUnavailable(503)
        return pages_for(query)

    def write(keyword: str, pages: list[Page]) -> Draft:
        look("write")
        # The first answer is invalid, so that writing waits before a retry too.
        return Draft("" if len(writes.keywords) == 1 else "A definition.", [1], "a-model", 1, 1)

    writes = Writes(write)

    researcher = Researcher(
        harness.factory,
        Search(search),
        writes,
        Pace(1, clock=clock, sleep=lambda seconds: look("turn")),
        sleep=lambda seconds: look("retry"),
    )
    claimed = claim_next(harness.db, 10)
    assert claimed is not None

    assert researcher.run(claimed) == "finished"

    places = [place for place, _ in seen]
    assert places == ["search", "retry", "turn", "search", "write", "retry", "write"]
    assert [checked_out for _, checked_out in seen] == [0] * len(seen)


@pytest.mark.parametrize("waiting", ["before a retry", "for a service"])
def test_stopping(harness: Harness, caplog: pytest.LogCaptureFixture, waiting: str) -> None:
    caplog.set_level(logging.INFO)
    owner = make_account(harness.db)
    in_a_retry = waiting == "before a retry"
    open_runs = 1 if in_a_retry else 5
    run_ids = harness.queue(owner, *(f"keyword {number}" for number in range(open_runs)))
    release = harness.gate()
    entered = Gauge()

    def search(query: str) -> list[Page]:
        if in_a_retry:
            harness.stop.set()
            raise SearchUnavailable(503)
        with entered:
            assert release.wait(LIMIT)
        return pages_for(query)

    service = Search(search)
    # A run that waits before a retry ends by itself. One that waits for a service does not, so
    # the worker gives up on it: after the 10 seconds, which here pass on the fake clock.
    worker, watched = harness.worker(service, Writes(), stop_seconds=5 if in_a_retry else 10)
    final_waits: list[float | None] = []
    stopped_at: list[float] = []

    class FinalWait(threading.Condition):
        def wait_for[Result](
            self, predicate: Callable[[], Result], timeout: float | None = None
        ) -> Result:
            final_waits.append(timeout)
            harness.clock.now += timeout or 1_000
            return predicate()

    if not in_a_retry:
        assert loop.STOP_SECONDS == 10
        worker._changed = FinalWait()

        def done() -> bool:
            if entered.now < 5:
                return False
            # Saved while the five are open: a stopping worker takes no new work.
            run_ids.extend(harness.queue(owner, "too late"))
            stopped_at.append(harness.clock.now)
            return True

        harness.stop.done = done

    worker.run(harness.stop)

    assert not harness.stop.timed_out
    for run_id in run_ids:
        stored = harness.runs()[run_id]
        assert outcome_of(stored) == ("queued", None, 0)
        assert stored["claim_token"] is None
    if in_a_retry:
        # The run gave itself back.
        assert "Stopping, with 0 open runs to return" in caplog.messages
        assert service.queries == ["keyword 0"]
    else:
        assert "Stopping, with 5 open runs to return" in caplog.messages
        assert final_waits == [10]
        assert harness.clock.now - stopped_at[0] <= 11
        assert len(service.queries) == 5
        # A service that answers later cannot save anything.
        release.set()
        wait_until(lambda: watched.gauge.now == 0)
        assert table(harness.db, Summary) == []
        assert [outcome_of(harness.runs()[run_id]) for run_id in run_ids] == [
            ("queued", None, 0)
        ] * 6


def test_a_run_claimed_while_stopping_is_returned(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = make_account(harness.db)
    [run_id] = harness.queue(owner, "osmosis")

    def claim_and_stop(db: Session, daily_limit: int) -> ClaimedRun | None:
        claimed = claim_next(db, daily_limit)
        harness.stop.set()
        return claimed

    monkeypatch.setattr(loop, "claim_next", claim_and_stop)
    service = Search()
    worker, _ = harness.worker(service, Writes())

    worker.run(harness.stop)

    assert outcome_of(harness.runs()[run_id]) == ("queued", None, 0)
    assert service.queries == []


def test_the_database_goes_away(harness: Harness, caplog: pytest.LogCaptureFixture) -> None:
    owner = make_account(harness.db)
    [first] = harness.queue(owner, "before")
    failures = 0
    second: list[uuid.UUID] = []

    def refuse(*args: object) -> None:
        nonlocal failures
        if failures:
            failures -= 1
            raise psycopg.OperationalError("secret row values")

    event.listen(harness.engine, "do_connect", refuse)
    worker, watched = harness.worker(Search(), Writes())

    def done() -> bool:
        nonlocal failures
        if not second:
            if harness.finished(1)() and watched.gauge.now == 0:
                # What a restart of Postgres does: the open connections die, and for a moment
                # no new one is accepted.
                failures = 2
                harness.db.execute(
                    text(
                        # Waits until each has ended, for 5 seconds at most.
                        "select pg_terminate_backend(pid, 5000) from pg_stat_activity"
                        " where application_name = 'worker-under-test'"
                    )
                )
                harness.db.commit()
                second.extend(harness.queue(owner, "after"))
            return False
        return harness.finished(2)()

    harness.stop.done = done
    worker.run(harness.stop)

    assert not harness.stop.timed_out
    assert failures == 0
    assert [outcome_of(harness.runs()[run_id]) for run_id in (first, *second)] == [
        ("succeeded", None, 1)
    ] * 2
    assert "Cannot read the queue: OperationalError" in caplog.messages
    assert 5 in harness.stop.waits
    assert "secret" not in caplog.text


def test_a_claim_in_flight_when_a_run_is_blocked(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = make_account(harness.db)
    first, second = harness.queue(owner, "first", "second")
    refuse = harness.gate()
    blocked: list[float] = []
    searches: list[tuple[str, float]] = []
    claim_times: list[float] = []
    during_the_pause: list[dict[uuid.UUID, dict[str, Any]]] = []

    def first_is_returned() -> bool:
        return bool(harness.runs()[first]["state"] == "queued")

    def slow_claim(db: Session, daily_limit: int) -> ClaimedRun | None:
        claimed = claim_next(db, daily_limit)
        claim_times.append(harness.clock.now)
        if claimed is not None and claimed.id == second and not refuse.is_set():
            # The second claim is made, and only now is the first run refused.
            refuse.set()
            wait_until(first_is_returned)
        return claimed

    def search(query: str) -> list[Page]:
        searches.append((query, harness.clock.now))
        if query == "first" and not blocked:
            assert refuse.wait(5)
            blocked.append(harness.clock.now)
            raise SearchBlocked(401)
        return pages_for(query)

    both_finished = harness.finished(2)

    def done() -> bool:
        if harness.clock.now > 100 and not during_the_pause:
            during_the_pause.append(harness.runs())
        return harness.clock.now > 900 and both_finished()

    monkeypatch.setattr(loop, "claim_next", slow_claim)

    harness.work_until(done, Search(search), Writes())

    [paused] = during_the_pause
    assert outcome_of(paused[second]) == ("queued", None, 0)
    assert paused[second]["claim_token"] is None
    # Not researched until the pause had ended, and then after the trial.
    assert [query for query, _ in searches] == ["first", "first", "second"]
    assert all(at >= blocked[0] + 900 for _, at in searches[1:])
    assert not any(blocked[0] < at < blocked[0] + 900 for at in claim_times)


def test_stopping_without_a_database_gives_up_at_once(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    owner = make_account(harness.db)
    harness.queue(owner, "one", "two", "three")
    release = harness.gate()
    entered = Gauge()
    returns: list[uuid.UUID] = []

    def search(query: str) -> list[Page]:
        with entered:
            assert release.wait(LIMIT)
        return pages_for(query)

    def return_run(
        db: Session, user_id: uuid.UUID, run_id: uuid.UUID, token: uuid.UUID, **values: object
    ) -> bool:
        returns.append(run_id)
        raise SQLAlchemyError("secret row values")

    monkeypatch.setattr(loop, "return_run", return_run)
    worker, watched = harness.worker(Search(search), Writes(), stop_seconds=0.01)
    harness.stop.done = lambda: entered.now == 3

    worker.run(harness.stop)

    assert not harness.stop.timed_out
    assert len(returns) == 1
    assert f"Run {returns[0]}: not returned, SQLAlchemyError" in caplog.messages
    assert "secret" not in caplog.text
    release.set()
    wait_until(lambda: watched.gauge.now == 0)


@pytest.mark.parametrize("step", ["claimed_text", "start_writing"])
def test_a_database_error_before_saving_returns_the_run(
    harness: Harness,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    step: str,
) -> None:
    owner = make_account(harness.db)
    [run_id] = harness.queue(owner, "osmosis")
    real = getattr(enrichment, step)
    errors: list[str] = []

    def fail_once(*args: Any) -> Any:
        if not errors:
            errors.append(step)
            raise SQLAlchemyError("secret row values")
        return real(*args)

    monkeypatch.setattr(research, step, fail_once)

    harness.work_until(harness.finished(1), Search(), Writes())

    # The first claim counted, so the run succeeded on its second.
    assert outcome_of(harness.runs()[run_id]) == ("succeeded", None, 2)
    assert f"Run {run_id}: unexpected SQLAlchemyError" in caplog.messages
    assert "secret" not in caplog.text


def test_an_unexpected_error(harness: Harness, caplog: pytest.LogCaptureFixture) -> None:
    owner = make_account(harness.db)
    broken, *others = harness.queue(owner, "broken", "one", "two")

    def search(query: str) -> list[Page]:
        if query == "broken":
            raise RuntimeError("secret row values")
        return pages_for(query)

    service = Search(search)
    harness.work_until(harness.finished(3), service, Writes())

    runs = harness.runs()
    assert outcome_of(runs[broken]) == ("failed", "INTERRUPTED", 3)
    assert [outcome_of(runs[run_id]) for run_id in others] == [("succeeded", None, 1)] * 2
    assert service.queries.count("broken") == 3
    assert caplog.messages.count(f"Run {broken}: unexpected RuntimeError") == 3
    assert "secret" not in caplog.text


@pytest.fixture
def library_logs(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Log as the worker's process does, with everything else at the lowest level."""
    loggers = [logging.getLogger(name) for name in ("anthropic", "httpx2", "httpcore2")]
    levels = [logger.level for logger in loggers]
    for logger in loggers:
        logger.setLevel(logging.NOTSET)
    monkeypatch.setenv("DATABASE_URL", "postgres://app:app@db.test:5432/study")
    monkeypatch.setenv("ENRICHMENT_ENABLED", "false")
    # `main` sets the levels and, with enrichment off, only waits to be stopped.
    monkeypatch.setattr(worker_main, "_run_until_stopped", lambda work, stop: 0)
    # It would take over the signals of the test run, Ctrl-C included.
    monkeypatch.setattr(worker_main, "_set_on_signal", lambda stop: None)
    try:
        assert worker_main.main() == 0
        yield
    finally:
        for logger, level in zip(loggers, levels, strict=True):
            logger.setLevel(level)


def test_logs(
    harness: Harness,
    library_logs: None,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    search_key, ai_key = "search-key-1f9c2e7b", "cc-test-6b1d0a9e"
    owner = make_account(harness.db)
    names = ["fine", "down", "refused", "rejected", "broken", "unsaved", "blocked"]
    keywords = [f"{name} secretkeyword" for name in names]
    run_ids = dict(zip(names, harness.queue(owner, *keywords), strict=True))
    echo = f"{search_key} {ai_key} secretkeyword secretpagetext secretdefinition"
    blocked: list[str] = []

    def answer_search(request: Received) -> Answer:
        query = request.json()["query"]
        if query.startswith("down"):
            return json_answer({"message": echo}, 503)
        return search_answer(
            {
                "title": "secrettitle",
                "url": "https://example.test/secretaddress",
                "content": f"secretpagetext {query}",
            }
        )

    def answer_writer(request: Received) -> Answer:
        keyword = json.loads(request.json()["messages"][0]["content"])["keyword"]
        if keyword.startswith("refused"):
            return message_answer(echo, stop_reason="refusal")
        if keyword.startswith("rejected"):
            return error_answer(400, echo)
        if keyword.startswith("blocked") and not blocked:
            blocked.append(keyword)
            return error_answer(401, echo)
        return definition_answer(f"secretdefinition {keyword}", [1])

    def start_writing(db: Session, user_id: uuid.UUID, run_id: uuid.UUID, token: uuid.UUID) -> bool:
        if run_id == run_ids["broken"]:
            raise RuntimeError(echo)
        return enrichment.start_writing(db, user_id, run_id, token)

    def save_result(db: Session, user_id: uuid.UUID, run_id: uuid.UUID, *rest: Any) -> bool:
        if run_id == run_ids["unsaved"]:
            raise SQLAlchemyError(echo)
        return enrichment.save_result(db, user_id, run_id, *rest)

    monkeypatch.setattr(research, "start_writing", start_writing)
    monkeypatch.setattr(research, "save_result", save_result)

    with serving(monkeypatch) as serve:
        search = GeekflareSearch(search_key, base_url=serve(answer_search).url, timeout=5)
        writer = CommandCodeWriter(
            ai_key, "claude-opus-5-6", base_url=serve(answer_writer).url, timeout=5
        )
        # All but the one whose result cannot be saved, which stays claimed. The refused account
        # causes a pause, so the runs are only read after it.
        all_but_one = harness.finished(6)
        harness.work_until(lambda: harness.clock.now > 900 and all_but_one(), search, writer)

    runs = harness.runs()
    assert {name: outcome_of(runs[run_id])[:2] for name, run_id in run_ids.items()} == {
        "fine": ("succeeded", None),
        "down": ("failed", "SEARCH_UNAVAILABLE"),
        "refused": ("failed", "AI_REFUSED"),
        "rejected": ("failed", "REQUEST_REJECTED"),
        "broken": ("failed", "INTERRUPTED"),
        "unsaved": ("processing", None),
        "blocked": ("succeeded", None),
    }
    # The failures were logged.
    for expected in (
        "SearchUnavailable, cause 503",
        "WriterRefused, cause refusal",
        "WriterRejected, cause 400",
        "WriterBlocked, cause 401",
        "unexpected RuntimeError",
        "not saved, SQLAlchemyError",
    ):
        assert expected in caplog.text
    for secret in (search_key, ai_key, "secret"):
        assert secret not in caplog.text


@pytest.mark.parametrize("number", [signal.SIGTERM, signal.SIGINT], ids=["SIGTERM", "SIGINT"])
def test_the_process(settings: Settings, number: signal.Signals) -> None:
    environment = {
        **os.environ,
        # Every setting, so that nothing comes from be/.env.
        "DATABASE_URL": settings.database_url.replace("+psycopg", ""),
        "APP_URL": APP_URL,
        "ENRICHMENT_ENABLED": "false",
        "ENRICHMENT_DAILY_LIMIT": "20",
        "SEARCH_PROVIDER": "geekflare",
        "SEARCH_API_KEY": "",
        "SEARCH_REQUESTS_PER_SECOND": "1",
        "COMMANDCODE_API_KEY": "",
        "SUMMARY_PROVIDER": "commandcode-cli",
        "SUMMARY_MODEL": "claude-opus-5-6",
    }
    process = subprocess.Popen(
        [sys.executable, "-m", "app.worker"],
        cwd=BE_DIR,
        env=environment,
        stderr=subprocess.PIPE,
        text=True,
    )
    lines: list[str] = []
    first_line = threading.Event()

    def read() -> None:
        assert process.stderr is not None
        for line in process.stderr:
            lines.append(line)
            first_line.set()

    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    try:
        assert first_line.wait(LIMIT), "nothing was logged"
        # At once: the signal must be handled from the first line on.
        process.send_signal(number)
        assert process.wait(LIMIT) == 0, lines
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(LIMIT)
        reader.join(LIMIT)
        if process.stderr is not None:
            process.stderr.close()
    assert sum("Enrichment is off" in line for line in lines) == 1


def test_saving_without_a_worker(settings: Settings, db: Session) -> None:
    owner = make_account(db)

    with client_with_enrichment(settings, True) as client:
        sign_in_as(client, db, owner)
        response = post_keyword(client, {"text": "osmosis"})

    assert response.status_code == 201
    assert response.json()["enrichment"] == QUEUED
    [stored] = table(db, EnrichmentRun)
    assert outcome_of(row(db, EnrichmentRun, stored["id"])) == ("queued", None, 0)
    assert stored["user_id"] == owner.id
