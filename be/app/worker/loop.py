"""Take runs from the queue and research a few at a time."""

import logging
import threading
import time
from collections.abc import Callable
from typing import Protocol

from sqlalchemy.orm import sessionmaker

from app.db.session import Session
from app.services.enrichment import return_run
from app.services.enrichment_queue import ClaimedRun, claim_next
from app.worker.research import Outcome
from app.worker.search import Stopped

logger = logging.getLogger(__name__)

MAX_OPEN_RUNS = 5
IDLE_SECONDS = 1.0
BUSY_SECONDS = 0.1
DATABASE_ERROR_SECONDS = 5.0
PAUSE_SECONDS = 15 * 60.0
STOP_SECONDS = 10.0


class RunsOne(Protocol):
    """The part of `Researcher` that the loop uses."""

    def run(self, claimed: ClaimedRun) -> Outcome: ...


class Worker:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        researcher: RunsOne,
        daily_limit: int,
        clock: Callable[[], float] = time.monotonic,
        *,
        stop_seconds: float = STOP_SECONDS,
        max_open_runs: int = MAX_OPEN_RUNS,
    ) -> None:
        self._session_factory = session_factory
        self._researcher = researcher
        self._daily_limit = daily_limit
        self._clock = clock
        self._stop_seconds = stop_seconds
        self._max_open_runs = max_open_runs
        # Guards everything below. Notified when a run is no longer open.
        self._changed = threading.Condition()
        self._open_runs: dict[ClaimedRun, bool] = {}
        # Set while a service refuses the account. Until a run gets past that, one runs at a time.
        self._paused_until: float | None = None

    def run(self, stop: threading.Event) -> None:
        """Work until `stop` is set, then give open runs a moment and return the rest."""
        while not stop.is_set():
            seconds = self._seconds_to_wait()
            if seconds == 0:
                seconds = self._start_next(stop)
            if seconds:
                stop.wait(seconds)
        self._finish()

    def _seconds_to_wait(self) -> float:
        """Return 0 when another run may start now."""
        with self._changed:
            limit = self._max_open_runs
            if self._paused_until is not None:
                left = self._paused_until - self._clock()
                if left > 0:
                    return min(left, IDLE_SECONDS)
                limit = 1
            return BUSY_SECONDS if len(self._open_runs) >= limit else 0

    def _start_next(self, stop: threading.Event) -> float:
        """Claim a run and start it. Returns how long to wait before looking again."""
        try:
            with self._session_factory() as db:
                claimed = claim_next(db, self._daily_limit)
        except Exception as error:
            # Only the type: the text of a database error can hold values of a row.
            logger.error("Cannot read the queue: %s", type(error).__name__)
            return DATABASE_ERROR_SECONDS
        if claimed is None:
            return IDLE_SECONDS
        with self._changed:
            paused_until = self._paused_until
            is_trial = paused_until is not None
            # Another run can be blocked while this one is being claimed.
            is_paused = paused_until is not None and self._clock() < paused_until
            may_start = not is_paused and not stop.is_set()
            if may_start:
                self._open_runs[claimed] = is_trial
        if not may_start:
            self._return(claimed, count_claim=False)
            return 0
        # A daemon, so that a service that does not answer cannot keep the process alive.
        threading.Thread(target=self._research, args=(claimed, is_trial), daemon=True).start()
        return 0

    def _research(self, claimed: ClaimedRun, is_trial: bool) -> None:
        started = self._clock()
        try:
            outcome = self._researcher.run(claimed)
        except Stopped:
            self._return(claimed, count_claim=False)
        except Exception as error:
            logger.error("Run %s: unexpected %s", claimed.id, type(error).__name__)
            # Counts, so that a run that always breaks ends after a few claims.
            self._return(claimed, count_claim=True)
        else:
            seconds = self._clock() - started
            logger.info("Run %s: %s after %.1f seconds", claimed.id, outcome, seconds)
            # Before the run goes back, or it could be claimed again at once.
            self._adjust(outcome, is_trial)
            if outcome == "blocked":
                self._return(claimed, count_claim=False)
        finally:
            with self._changed:
                del self._open_runs[claimed]
                self._changed.notify_all()

    def _adjust(self, outcome: Outcome, is_trial: bool) -> None:
        with self._changed:
            if outcome == "blocked":
                self._paused_until = self._clock() + PAUSE_SECONDS
                logger.warning("No new runs for %d minutes", PAUSE_SECONDS // 60)
            elif outcome == "finished" and is_trial:
                # A run from before the pause proves nothing, so only a trial ends it.
                self._paused_until = None

    def _return(self, claimed: ClaimedRun, *, count_claim: bool) -> bool:
        """Put the run back in the queue. False means the database did not answer."""
        try:
            with self._session_factory() as db:
                return_run(db, claimed.user_id, claimed.id, claimed.token, count_claim=count_claim)
        except Exception as error:
            # The claim runs out by itself, and the run is then claimed again.
            logger.error("Run %s: not returned, %s", claimed.id, type(error).__name__)
            return False
        return True

    def _finish(self) -> None:
        with self._changed:
            self._changed.wait_for(lambda: not self._open_runs, timeout=self._stop_seconds)
            left = list(self._open_runs)
        logger.info("Stopping, with %d open runs to return", len(left))
        for claimed in left:
            # Without a database, trying each run would only delay the exit.
            if not self._return(claimed, count_claim=False):
                break
