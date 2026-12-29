import logging
import signal
import sys
import threading
from collections.abc import Callable

from app.core.config import ConfigError, WorkerSettings, load_worker_settings
from app.db.session import make_engine, make_session_factory
from app.worker.loop import MAX_OPEN_RUNS, Worker
from app.worker.research import Researcher
from app.worker.search import PROVIDERS, Pace
from app.worker.writer import WRITERS

logger = logging.getLogger(__name__)

# Each run of the CLI needs about 180 MB of memory.
MAX_OPEN_CLI_RUNS = 2


def main() -> int:
    # First, so that a signal right after the start also ends the process as intended.
    stop = threading.Event()
    _set_on_signal(stop)
    try:
        settings = load_worker_settings()
    except ConfigError as error:
        print(error, file=sys.stderr)
        return 1

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    # At a lower level these can log a request, with the keyword and the page texts.
    for library in ("anthropic", "httpx2", "httpcore2"):
        logging.getLogger(library).setLevel(logging.WARNING)

    if settings.enrichment_enabled:
        return _run_until_stopped(lambda: _work(settings, stop), stop)
    logger.info("Enrichment is off")
    return _run_until_stopped(lambda: stop.wait(), stop)


def _work(settings: WorkerSettings, stop: threading.Event) -> None:
    engine = make_engine(settings.database_url)
    session_factory = make_session_factory(engine)
    researcher = Researcher(
        session_factory,
        PROVIDERS[settings.search_provider](settings.search_api_key.get_secret_value()),
        WRITERS[settings.summary_provider](
            settings.commandcode_api_key.get_secret_value(), settings.summary_model
        ),
        Pace(settings.search_requests_per_second, sleep=stop.wait),
        sleep=stop.wait,
    )
    logger.info("Looking for keywords")
    uses_cli = settings.summary_provider == "commandcode-cli"
    Worker(
        session_factory,
        researcher,
        settings.enrichment_daily_limit,
        max_open_runs=MAX_OPEN_CLI_RUNS if uses_cli else MAX_OPEN_RUNS,
    ).run(stop)


def _set_on_signal(stop: threading.Event) -> None:
    for number in (signal.SIGTERM, signal.SIGINT):
        signal.signal(number, lambda *_: stop.set())


def _run_until_stopped(work: Callable[[], object], stop: threading.Event) -> int:
    """Run `work` until a signal sets `stop`. Ending without one is an error."""
    if stop.is_set():
        return 0
    # Not in the main thread: a signal handler runs there, and setting an event while the same
    # thread is inside its `wait` can block forever.
    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    # In short steps: one long `join` sleeps through a signal that arrives just before it.
    while thread.is_alive():
        thread.join(timeout=0.5)
    return 0 if stop.is_set() else 1


if __name__ == "__main__":
    sys.exit(main())
