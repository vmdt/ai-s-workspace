"""What the worker knows about searching the web. Each service has an adapter in its own file.

To add a service, write its adapter and add one line to `PROVIDERS`.
"""

import importlib
import threading
import time
from collections.abc import Callable
from concurrent.futures import Future
from dataclasses import dataclass
from typing import Protocol, cast


# No generated repr here: it would show page text.
@dataclass(frozen=True, repr=False)
class Page:
    title: str
    url: str
    text: str


class SearchProvider(Protocol):
    def search(self, query: str) -> list[Page]:
        """Return the pages found, best first, or raise one of the errors below."""
        ...


class ServiceError(Exception):
    """A failed call to a service outside the app.

    `cause` is a status code or the name of an error type. It is logged, so it must never hold a
    key, a keyword or anything the service answered.
    """

    def __init__(self, cause: int | str | None = None) -> None:
        super().__init__(cause)
        self.cause = cause


class SearchUnavailable(ServiceError):
    """May pass, so it is worth another try."""


class SearchBlocked(ServiceError):
    """A problem with the account, such as a wrong key or no credit."""


class SearchRejected(ServiceError):
    """The service refuses this request itself."""


class Stopped(Exception):
    """The worker is stopping, so a wait ended early."""


def _adapter(module: str, name: str) -> Callable[[str], SearchProvider]:
    def create(api_key: str) -> SearchProvider:
        # Imported on use, because the adapters import this module.
        adapter = getattr(importlib.import_module(f"app.worker.{module}"), name)
        return cast(SearchProvider, adapter(api_key))

    return create


PROVIDERS: dict[str, Callable[[str], SearchProvider]] = {
    "geekflare": _adapter("geekflare", "GeekflareSearch"),
}


class Pace:
    """Spaces out the requests of all threads. `sleep` answers True when the worker is stopping."""

    def __init__(
        self,
        per_second: float,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], bool | None] = time.sleep,
    ) -> None:
        self._interval = 1 / per_second
        self._clock = clock
        self._sleep = sleep
        self._lock = threading.Lock()
        self._next_turn: float | None = None

    def wait(self) -> None:
        with self._lock:
            now = self._clock()
            turn = now if self._next_turn is None else max(now, self._next_turn)
            self._next_turn = turn + self._interval
        # Outside the lock, so that other threads can take their turn meanwhile.
        if turn > now and self._sleep(turn - now):
            raise Stopped


def call_within[Result](seconds: float, call: Callable[[], Result]) -> Result:
    """Return what `call` returns, or raise TimeoutError once `seconds` have passed.

    A library's own timeouts cover each part of a request, and some parts, such as looking up an
    address, cannot be interrupted. So the call gets its own thread, which is left behind when it
    takes too long. `call` needs time limits of its own, or that thread never ends.
    """
    result: Future[Result] = Future()

    def run() -> None:
        try:
            result.set_result(call())
        except BaseException as error:
            result.set_exception(error)

    threading.Thread(target=run, daemon=True).start()
    return result.result(timeout=seconds)
