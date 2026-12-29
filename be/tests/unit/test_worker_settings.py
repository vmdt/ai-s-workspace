import logging
import threading
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from app.core import config
from app.core.config import ConfigError, Settings, load_worker_settings
from app.worker import __main__ as worker_main
from app.worker.search import PROVIDERS
from app.worker.writer import WRITERS

PASSWORD = "s3cret-password"
SEARCH_KEY = "search-key-1f9c2e7b"
AI_KEY = "cc-test-6b1d0a9e"
DATABASE = f"postgres://app:{PASSWORD}@db.test:5432/study"
PREFIX = "Missing or invalid environment variables: "
OPTIONAL = (
    "ENRICHMENT_ENABLED",
    "ENRICHMENT_DAILY_LIMIT",
    "SEARCH_PROVIDER",
    "SEARCH_API_KEY",
    "SEARCH_REQUESTS_PER_SECOND",
    "SUMMARY_PROVIDER",
    "COMMANDCODE_API_KEY",
    "ANTHROPIC_API_KEY",
    "SUMMARY_MODEL",
)


@pytest.fixture(autouse=True)
def environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    # Keeps a developer's be/.env and shell out of these tests.
    monkeypatch.setattr(config, "ENV_FILE", tmp_path / ".env")
    monkeypatch.setenv("DATABASE_URL", DATABASE)
    for name in OPTIONAL:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def no_signal_handlers(monkeypatch: pytest.MonkeyPatch) -> None:
    """`main` would take over the signals of the test run, Ctrl-C included."""
    monkeypatch.setattr(worker_main, "_set_on_signal", lambda stop: None)


@pytest.fixture(autouse=True)
def library_log_levels() -> Iterator[None]:
    """`main` sets these, so put them back."""
    loggers = [logging.getLogger(name) for name in ("anthropic", "httpx2", "httpcore2")]
    levels = [logger.level for logger in loggers]
    yield
    for logger, level in zip(loggers, levels, strict=True):
        logger.setLevel(level)


def switch_on(monkeypatch: pytest.MonkeyPatch, **values: str) -> None:
    for name, value in {
        "ENRICHMENT_ENABLED": "true",
        "SEARCH_API_KEY": SEARCH_KEY,
        "COMMANDCODE_API_KEY": AI_KEY,
        **values,
    }.items():
        monkeypatch.setenv(name, value)


def error_message(keys_required: bool = False) -> str:
    with pytest.raises(ConfigError) as raised:
        load_worker_settings(keys_required=keys_required)
    assert raised.value.__cause__ is None
    assert raised.value.__context__ is None
    message = str(raised.value)
    for secret in (SEARCH_KEY, AI_KEY, PASSWORD):
        assert secret not in message
        assert secret not in repr(raised.value)
    return message


def test_the_defaults_leave_enrichment_off_without_keys() -> None:
    settings = load_worker_settings()

    assert settings.enrichment_enabled is False
    assert settings.enrichment_daily_limit == 20
    assert settings.search_provider == "geekflare"
    assert settings.search_requests_per_second == 1
    assert settings.summary_provider == "commandcode-cli"
    assert settings.summary_model == "deepseek/deepseek-v4.1-flash"
    assert settings.search_api_key.get_secret_value() == ""
    assert settings.commandcode_api_key.get_secret_value() == ""


def test_off_it_needs_neither_keys_nor_a_known_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SEARCH_PROVIDER", "unknown")
    monkeypatch.setenv("SUMMARY_PROVIDER", "unknown")

    assert load_worker_settings().enrichment_enabled is False


def test_on_with_both_keys_and_none_in_the_repr(monkeypatch: pytest.MonkeyPatch) -> None:
    switch_on(monkeypatch)

    settings = load_worker_settings()

    assert settings.enrichment_enabled is True
    assert settings.search_api_key.get_secret_value() == SEARCH_KEY
    assert settings.commandcode_api_key.get_secret_value() == AI_KEY
    for secret in (SEARCH_KEY, AI_KEY, PASSWORD):
        assert secret not in f"{settings!r} {settings}"


@pytest.mark.parametrize("name", ["SEARCH_API_KEY", "COMMANDCODE_API_KEY"])
@pytest.mark.parametrize(
    "value",
    [None, "", "two words", "khoá", "line\nbreak", " padded "],
    ids=["missing", "empty", "a space", "not ASCII", "a line break", "padded"],
)
def test_on_each_key_is_required(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str | None
) -> None:
    switch_on(monkeypatch)
    if value is None:
        monkeypatch.delenv(name)
    else:
        monkeypatch.setenv(name, value)

    assert error_message() == PREFIX + name


def test_the_comparison_needs_the_keys_while_off() -> None:
    assert error_message(keys_required=True) == f"{PREFIX}SEARCH_API_KEY, COMMANDCODE_API_KEY"


def test_the_key_of_another_ai_service_is_not_read(monkeypatch: pytest.MonkeyPatch) -> None:
    switch_on(monkeypatch)
    monkeypatch.delenv("COMMANDCODE_API_KEY")
    monkeypatch.setenv("ANTHROPIC_API_KEY", AI_KEY)

    assert error_message() == PREFIX + "COMMANDCODE_API_KEY"

    monkeypatch.setenv("ENRICHMENT_ENABLED", "false")
    settings = load_worker_settings()
    assert settings.commandcode_api_key.get_secret_value() == ""
    assert AI_KEY not in settings.model_dump().values()
    assert "anthropic_api_key" not in type(settings).model_fields


@pytest.mark.parametrize("provider", ["brave", "", SEARCH_KEY], ids=["brave", "empty", "a key"])
def test_an_unknown_provider_lists_the_known_ones(
    monkeypatch: pytest.MonkeyPatch, provider: str
) -> None:
    switch_on(monkeypatch, SEARCH_PROVIDER=provider)

    assert error_message() == f"{PREFIX}SEARCH_PROVIDER (known: geekflare)"


@pytest.mark.parametrize("provider", ["openai", "", AI_KEY], ids=["openai", "empty", "a key"])
def test_an_unknown_writer_lists_the_known_ones(
    monkeypatch: pytest.MonkeyPatch, provider: str
) -> None:
    switch_on(monkeypatch, SUMMARY_PROVIDER=provider)

    assert error_message() == f"{PREFIX}SUMMARY_PROVIDER (known: commandcode-cli, commandcode-api)"


def test_the_invalid_settings_are_named_in_order(monkeypatch: pytest.MonkeyPatch) -> None:
    switch_on(
        monkeypatch,
        SEARCH_PROVIDER="unknown",
        SEARCH_API_KEY="",
        SUMMARY_PROVIDER="unknown",
        COMMANDCODE_API_KEY="",
    )

    assert error_message() == (
        f"{PREFIX}SEARCH_PROVIDER (known: geekflare), SEARCH_API_KEY, "
        "SUMMARY_PROVIDER (known: commandcode-cli, commandcode-api), COMMANDCODE_API_KEY"
    )


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("ENRICHMENT_DAILY_LIMIT", "-1"),
        ("SEARCH_REQUESTS_PER_SECOND", "0"),
        ("SEARCH_REQUESTS_PER_SECOND", "0.49"),
        ("SEARCH_REQUESTS_PER_SECOND", "inf"),
        ("SEARCH_REQUESTS_PER_SECOND", "nan"),
        ("SUMMARY_MODEL", ""),
    ],
)
def test_an_invalid_value_is_named(monkeypatch: pytest.MonkeyPatch, name: str, value: str) -> None:
    switch_on(monkeypatch, **{name: value})

    assert error_message() == PREFIX + name


def test_the_api_never_loads_the_keys() -> None:
    assert set(Settings.model_fields) == {"database_url", "app_url", "enrichment_enabled"}


def run_main(monkeypatch: pytest.MonkeyPatch) -> int:
    """Run `main` without signal handlers or a thread: the work starts with the stop already set."""

    def run_until_stopped(work: Callable[[], object], stop: threading.Event) -> int:
        stop.set()
        work()
        return 0

    monkeypatch.setattr(worker_main, "_run_until_stopped", run_until_stopped)
    return worker_main.main()


def test_off_it_says_so_once_and_opens_no_connection(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, no_connections: None
) -> None:
    def work(*args: object) -> None:
        pytest.fail("the worker started although enrichment is off")

    monkeypatch.setattr(worker_main, "_work", work)
    caplog.set_level(logging.INFO)

    assert run_main(monkeypatch) == 0

    assert caplog.messages == ["Enrichment is off"]


def test_a_configuration_error_ends_the_start(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    switch_on(monkeypatch, SEARCH_API_KEY="")

    assert worker_main.main() == 1

    output = capsys.readouterr()
    assert output.err == f"{PREFIX}SEARCH_API_KEY\n"
    assert AI_KEY not in output.out + output.err


@pytest.mark.parametrize(
    ("chosen", "writer", "open_runs"),
    [
        (None, "commandcode-cli", 2),
        ("commandcode-cli", "commandcode-cli", 2),
        ("commandcode-api", "commandcode-api", 5),
    ],
    ids=["the default", "the CLI", "the API"],
)
def test_each_setting_reaches_its_part(
    monkeypatch: pytest.MonkeyPatch, chosen: str | None, writer: str, open_runs: int
) -> None:
    if chosen is not None:
        monkeypatch.setenv("SUMMARY_PROVIDER", chosen)
    switch_on(
        monkeypatch,
        ENRICHMENT_DAILY_LIMIT="7",
        SEARCH_REQUESTS_PER_SECOND="3",
        SUMMARY_MODEL="a-model",
    )
    built: dict[str, Any] = {}

    class Worker:
        def __init__(
            self,
            session_factory: object,
            researcher: object,
            daily_limit: int,
            *,
            max_open_runs: int,
        ) -> None:
            built["daily_limit"] = daily_limit
            built["max_open_runs"] = max_open_runs

        def run(self, stop: threading.Event) -> None:
            built["stop"] = stop

    def pace(per_second: float, sleep: object) -> object:
        built["pace"] = (per_second, sleep)
        return "pace"

    def researcher(*args: object, sleep: object) -> object:
        built["researcher"] = (args[1:], sleep)
        return "researcher"

    monkeypatch.setitem(PROVIDERS, "geekflare", lambda key: ("search", key))
    for name in list(WRITERS):
        monkeypatch.setitem(WRITERS, name, lambda key, model, name=name: (name, key, model))
    monkeypatch.setattr(worker_main, "Pace", pace)
    monkeypatch.setattr(worker_main, "Researcher", researcher)
    monkeypatch.setattr(worker_main, "Worker", Worker)

    assert run_main(monkeypatch) == 0

    stop = built["stop"]
    assert built["daily_limit"] == 7
    assert built["max_open_runs"] == open_runs
    # Every wait of a run ends when the worker is stopping.
    assert built["pace"] == (3, stop.wait)
    assert built["researcher"] == (
        (("search", SEARCH_KEY), (writer, AI_KEY, "a-model"), "pace"),
        stop.wait,
    )


def test_the_slowest_pace_that_is_accepted(monkeypatch: pytest.MonkeyPatch) -> None:
    switch_on(monkeypatch, SEARCH_REQUESTS_PER_SECOND="0.5")

    assert load_worker_settings().search_requests_per_second == 0.5


def test_the_signals_are_handled_before_anything_else(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    steps: list[tuple[str, object]] = []

    def load() -> object:
        steps.append(("settings", None))
        return load_worker_settings()

    def set_on_signal(stop: threading.Event) -> None:
        assert caplog.messages == []
        steps.append(("signals", stop))

    def run_until_stopped(work: Callable[[], object], stop: threading.Event) -> int:
        steps.append(("run", stop))
        return 0

    monkeypatch.setattr(worker_main, "load_worker_settings", load)
    monkeypatch.setattr(worker_main, "_set_on_signal", set_on_signal)
    monkeypatch.setattr(worker_main, "_run_until_stopped", run_until_stopped)

    assert worker_main.main() == 0

    assert [name for name, _ in steps] == ["signals", "settings", "run"]
    # A signal sets the same event that the work waits on.
    assert steps[0][1] is steps[2][1]


def test_a_stop_before_the_start_starts_no_work() -> None:
    stop = threading.Event()
    stop.set()
    started: list[bool] = []

    assert worker_main._run_until_stopped(lambda: started.append(True), stop) == 0

    assert started == []


def test_work_that_ends_without_a_stop_is_an_error() -> None:
    started: list[bool] = []

    assert worker_main._run_until_stopped(lambda: started.append(True), threading.Event()) == 1

    assert started == [True]
