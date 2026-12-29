"""Look up one keyword: search, write, check, save."""

import logging
import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlsplit

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker

from app.db.session import Session
from app.services.enrichment import (
    NewSource,
    RunError,
    claimed_text,
    fail_run,
    save_result,
    start_writing,
)
from app.services.enrichment_queue import ClaimedRun
from app.worker.search import (
    Pace,
    Page,
    SearchBlocked,
    SearchProvider,
    SearchRejected,
    SearchUnavailable,
    ServiceError,
    Stopped,
)
from app.worker.writer import (
    Draft,
    Writer,
    WriterBlocked,
    WriterLimited,
    WriterRefused,
    WriterRejected,
    WriterUnavailable,
)

logger = logging.getLogger(__name__)

# `finished` covers a success and every failure that is the keyword's own. `blocked` leaves the run
# claimed, for the caller to return. `lost` means the run is no longer this worker's to change.
Outcome = Literal["finished", "unavailable", "blocked", "lost"]
# Waits for a number of seconds, and answers True when the worker is stopping.
Sleep = Callable[[float], bool | None]

RETRY_WAITS = (5, 15)
MAX_URL_LENGTH = 2_048
MAX_TITLE_LENGTH = 300
MAX_DEFINITION_LENGTH = 1_000

# What `is_storable` refuses: NUL and lone surrogates.
_NOT_STORABLE = re.compile("[\x00\ud800-\udfff]")
# What `urlsplit` lets through in a host, although no host can have it.
_NOT_IN_HOST = re.compile(r"""[\s\\"'<>]""")

_FAILURES: dict[type[Exception], tuple[RunError, Outcome]] = {
    SearchUnavailable: ("SEARCH_UNAVAILABLE", "unavailable"),
    WriterUnavailable: ("AI_UNAVAILABLE", "unavailable"),
    SearchRejected: ("REQUEST_REJECTED", "finished"),
    WriterRejected: ("REQUEST_REJECTED", "finished"),
    WriterRefused: ("AI_REFUSED", "finished"),
}


class NoSources(Exception):
    """Nothing usable was found, or the definition names none of it."""


@dataclass(frozen=True, repr=False)
class Summary:
    definition: str
    sources: list[NewSource]
    draft: Draft


class Researcher:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        search: SearchProvider,
        writer: Writer,
        pace: Pace,
        sleep: Sleep,
    ) -> None:
        self._session_factory = session_factory
        self._search = search
        self._writer = writer
        self._pace = pace
        self._sleep = sleep
        # Pages of runs that are blocked at writing, so that they do not cost a second search.
        self._kept_pages: dict[uuid.UUID, list[Page]] = {}

    def run(self, claimed: ClaimedRun) -> Outcome:
        """Look up the run's keyword and record the result.

        Raises Stopped when the worker stops during a wait. The run is then still claimed.
        """
        pages = self._kept_pages.pop(claimed.id, None)
        # Each database step has its own session, so none is open while a service answers.
        with self._session_factory() as db:
            keyword = claimed_text(db, claimed.user_id, claimed.id, claimed.token)
        if keyword is None:
            return "lost"
        label = f"Run {claimed.id}"
        try:
            if pages is None:
                pages = find_pages(self._search, self._pace, self._sleep, keyword, label)
            with self._session_factory() as db:
                if not start_writing(db, claimed.user_id, claimed.id, claimed.token):
                    return "lost"
            summary = write_summary(self._writer, self._sleep, keyword, pages, label)
        # Before `_FAILURES`, where a limit would count as any other unavailable service.
        except (SearchBlocked, WriterBlocked, WriterLimited) as error:
            _log_error(label, error)
            if pages is not None:
                self._kept_pages[claimed.id] = pages
            return "blocked"
        except NoSources:
            return self._fail(claimed, "NO_SOURCES", "finished")
        except tuple(_FAILURES) as error:
            _log_error(label, error)
            # Not a lookup by type: an adapter may raise an error of its own that extends one.
            found = next(result for kind, result in _FAILURES.items() if isinstance(error, kind))
            return self._fail(claimed, *found)
        return self._save(claimed, summary)

    def _save(self, claimed: ClaimedRun, summary: Summary) -> Outcome:
        with self._session_factory() as db:
            return self._record(
                claimed,
                "finished",
                lambda: save_result(
                    db,
                    claimed.user_id,
                    claimed.id,
                    claimed.token,
                    summary.definition,
                    summary.draft.model,
                    summary.sources,
                ),
            )

    def _fail(self, claimed: ClaimedRun, error: RunError, outcome: Outcome) -> Outcome:
        logger.info("Run %s: failed with %s", claimed.id, error)
        with self._session_factory() as db:
            return self._record(
                claimed,
                outcome,
                lambda: fail_run(db, claimed.user_id, claimed.id, claimed.token, error),
            )

    def _record(self, claimed: ClaimedRun, outcome: Outcome, write: Callable[[], bool]) -> Outcome:
        try:
            return outcome if write() else "lost"
        except SQLAlchemyError as error:
            # It may have been saved or not. The claim runs out, and the queue then decides.
            logger.error("Run %s: not saved, %s", claimed.id, type(error).__name__)
            return "lost"


def find_pages(
    search: SearchProvider, pace: Pace, sleep: Sleep, keyword: str, label: str
) -> list[Page]:
    """Search, with retries, and return the pages that can be used. Raises NoSources for none."""

    def attempt() -> list[Page]:
        pace.wait()
        return search.search(keyword)

    pages = clean_pages(_with_retries(attempt, SearchUnavailable, sleep, label))
    if not pages:
        raise NoSources
    return pages


def write_summary(
    writer: Writer, sleep: Sleep, keyword: str, pages: list[Page], label: str
) -> Summary:
    """Write the definition, with retries, and match it to its sources. Raises NoSources."""

    def attempt() -> tuple[str, Draft]:
        draft = writer.write(keyword, pages)
        definition = _storable(draft.definition).strip()
        if not definition or len(definition) > MAX_DEFINITION_LENGTH:
            raise WriterUnavailable("InvalidDefinition")
        return definition, draft

    definition, draft = _with_retries(attempt, WriterUnavailable, sleep, label)
    # The model returns only numbers, so it cannot make up a name or an address.
    numbers = dict.fromkeys(n for n in draft.source_numbers if 1 <= n <= len(pages))
    if not numbers:
        raise NoSources
    sources = [NewSource(title=pages[n - 1].title, url=pages[n - 1].url) for n in numbers]
    return Summary(definition=definition, sources=sources, draft=draft)


def clean_pages(pages: list[Page]) -> list[Page]:
    """Keep the pages that have text and an address that can be shown as a link."""
    return [cleaned for page in pages if (cleaned := _clean_page(page)) is not None]


def _clean_page(page: Page) -> Page | None:
    url = _storable(page.url).strip()
    text = _storable(page.text).strip()
    # `urlsplit` ignores line breaks and tabs in an address instead of refusing it.
    if not text or not url.isprintable() or len(url) > MAX_URL_LENGTH:
        return None
    try:
        parts = urlsplit(url)
        host = parts.hostname
        # The port is checked only when it is read.
        _ = parts.port
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not host or _NOT_IN_HOST.search(host):
        return None
    title = _storable(page.title).strip()[:MAX_TITLE_LENGTH]
    # `urlsplit` returns the scheme in lowercase, which is how the database wants it.
    url = parts.scheme + url[len(parts.scheme) :]
    return Page(title=title or host[:MAX_TITLE_LENGTH], url=url, text=text)


def _storable(text: str) -> str:
    return _NOT_STORABLE.sub("", text)


def _with_retries[Result](
    attempt: Callable[[], Result], may_pass: type[ServiceError], sleep: Sleep, label: str
) -> Result:
    for seconds in RETRY_WAITS:
        try:
            return attempt()
        except may_pass as error:
            _log_error(label, error)
        if sleep(seconds):
            raise Stopped
    return attempt()


def _log_error(label: str, error: Exception) -> None:
    logger.warning("%s: %s, cause %s", label, type(error).__name__, getattr(error, "cause", None))
