"""The writer that runs the Command Code CLI, with a stand-in program in its place."""

import errno
import json
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from app.worker.commandcode_cli import CommandCodeCliWriter
from app.worker.search import Page, ServiceError
from app.worker.writer import (
    INSTRUCTIONS,
    WRITERS,
    CommandCodeWriter,
    Draft,
    WriterBlocked,
    WriterLimited,
    WriterRefused,
    WriterRejected,
    WriterUnavailable,
)
from tests.support.services import MODEL, assert_hides

BE_DIR = Path(__file__).resolve().parents[2]
KEY = "cc-test-6b1d0a9e"
KEYWORD = "từ khoá bí mật"
PAGE_TEXT = "Nội dung trang bí mật."
PAGES = [Page("Trang một", "https://one.example.test/a", PAGE_TEXT)]
# What the CLI could print. It must not come out again.
ECHO = f"echo {KEY} {KEYWORD} {PAGE_TEXT}"
ANSWER = '{"definition": "Một định nghĩa.", "source_numbers": [2, 1]}'
USAGE = {"inputTokens": 120, "outputTokens": 30, "cacheReadTokens": 5, "cacheWriteTokens": 7}
ACCOUNT_CODES = [
    "unsupported_model",
    "session_id_required",
    "upgrade_required",
    "model_region_unavailable",
    "cmd_zdr_no_providers",
]
REFUSAL_CODES = ["content_policy_refused", "upstream_refused"]
# Seconds that a program which hangs is given.
SHORT = 0.8
DECLINED = "Error: the model declined this request (not retried automatically)"
LIMITED = f"POST /v1/generate → 429 rate_limit: {ECHO}"
OVERLOADED = f"POST /v1/generate → 529 overloaded: {ECHO}"

# It is told what to do by a file beside it, because it gets no variables of ours.
PROGRAM = """
import json, os, signal, sys, time
from pathlib import Path

here = Path(__file__).parent
plan = json.loads((here / "plan.json").read_text(encoding="utf-8"))
cli = Path(os.environ["HOME"], ".commandcode")
record = {
    "argv": sys.argv[1:],
    "env": dict(os.environ),
    "cwd": os.getcwd(),
    "found_in_cwd": os.listdir("."),
    "stdin": sys.stdin.buffer.read().decode("utf-8"),
    "files": {path.name: path.read_text(encoding="utf-8") for path in cli.iterdir()},
    "pids": [os.getpid()],
}
if plan.get("ignore_term"):
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
sys.stdout.buffer.write(("a" * plan.get("padding", 0) + "\\n").encode())
sys.stdout.buffer.write(plan.get("stdout", "").encode())
sys.stdout.flush()
sys.stderr.buffer.write(plan.get("stderr", "").encode())
sys.stderr.flush()
if plan.get("child"):
    # It keeps the outputs open.
    child = os.fork()
    if child == 0:
        time.sleep(30)
        os._exit(0)
    record["pids"].append(child)
(here / "record.part").write_text(json.dumps(record), encoding="utf-8")
os.replace(here / "record.part", here / "record.json")
time.sleep(plan.get("sleep", 0))
if plan.get("signal"):
    os.kill(os.getpid(), plan["signal"])
sys.exit(plan.get("exit", 0))
"""


class StandIn:
    def __init__(self, directory: Path, program: Path) -> None:
        self.directory = directory
        # A link: macOS checks each new program when it first runs, which takes a while.
        self.command = directory / "command-code"
        self.command.symlink_to(program)
        self.plan()

    def plan(self, **plan: object) -> None:
        (self.directory / "plan.json").write_text(json.dumps(plan), encoding="utf-8")

    def writer(self, timeout: float = 10) -> CommandCodeCliWriter:
        return CommandCodeCliWriter(KEY, MODEL, str(self.command), timeout)

    def record(self) -> dict[str, Any]:
        record: dict[str, Any] = json.loads(
            (self.directory / "record.json").read_text(encoding="utf-8")
        )
        return record


@pytest.fixture(scope="module")
def program(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("stand-in") / "program"
    path.write_text(f"#!{sys.executable} -IS\n{PROGRAM}", encoding="utf-8")
    path.chmod(0o755)
    return path


@pytest.fixture
def stand_in(tmp_path: Path, program: Path) -> StandIn:
    return StandIn(tmp_path, program)


def result_line(**changes: object) -> str:
    result = {"type": "result", "subtype": "success", "finalText": ANSWER, "usage": USAGE}
    # So that characters such as U+2028 are written as they are.
    return json.dumps({**result, **changes}, ensure_ascii=False)


def error_line(message: str) -> str:
    return result_line(subtype="error", error=message, finalText=None)


def failure(
    writer: CommandCodeCliWriter, keyword: str = KEYWORD, pages: list[Page] = PAGES
) -> ServiceError:
    with pytest.raises(ServiceError) as raised:
        writer.write(keyword, pages)
    texts = [page.text for page in pages]
    assert_hides(raised.value, KEY, keyword, *texts, "echo")
    return raised.value


def assert_means(
    stand_in: StandIn, error: type[ServiceError], cause: str, keyword: str = KEYWORD
) -> None:
    raised = failure(stand_in.writer(), keyword=keyword)

    assert (type(raised), raised.cause) == (error, cause)


def assert_nothing_is_left(record: dict[str, Any]) -> None:
    """The directories of the call are gone, and so are its processes."""
    assert not Path(record["env"]["HOME"]).exists()
    assert not Path(record["cwd"]).exists()
    deadline = time.monotonic() + 3
    for pid in record["pids"]:
        while True:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                break
            assert time.monotonic() < deadline, "a process is still running"
            threading.Event().wait(0.01)


def test_the_arguments(stand_in: StandIn) -> None:
    stand_in.plan(stdout=result_line())

    stand_in.writer().write(KEYWORD, PAGES)

    arguments = stand_in.record()["argv"]
    assert arguments == [
        "-p",
        "--output-format",
        "json",
        "--no-session",
        "--skip-onboarding",
        "--safe-mode",
        "--no-skills",
        "--no-auto-update",
        "--permission-mode",
        "dont-ask",
        "--max-turns",
        "1",
        "-m",
        MODEL,
    ]
    for private in (KEY, KEYWORD, PAGE_TEXT):
        assert private not in " ".join(arguments)


def test_the_environment_holds_nothing_else_of_the_workers(
    stand_in: StandIn, monkeypatch: pytest.MonkeyPatch
) -> None:
    others = {
        "DATABASE_URL": "postgres://app:database-password@db.test/study",
        "SEARCH_API_KEY": "search-key-1f9c2e7b",
        "ANTHROPIC_API_KEY": "developer-api-key",
    }
    for name, value in others.items():
        monkeypatch.setenv(name, value)
    stand_in.plan(stdout=result_line())

    stand_in.writer().write(KEYWORD, PAGES)

    record = stand_in.record()
    environment = record["env"]
    # The system adds these by itself.
    for name in ("__CF_USER_TEXT_ENCODING", "LC_CTYPE"):
        environment.pop(name, None)
    home, work = environment.pop("HOME"), environment.pop("TMPDIR")
    assert environment == {
        "PATH": os.environ["PATH"],
        "LANG": "en_US.UTF-8",
        "COMMAND_CODE_API_KEY": KEY,
        "CMD_ZDR": "1",
        "DO_NOT_TRACK": "1",
        "COMMANDCODE_SKIP_UPDATES": "1",
        "CMD_DISABLE_NOTICES": "1",
    }
    # An empty directory of its own to work in, and a home that is not the user's.
    assert record["found_in_cwd"] == []
    assert Path(work).resolve() == Path(record["cwd"]).resolve()
    assert not Path(record["cwd"]).resolve().is_relative_to(BE_DIR.parent)
    assert Path(home).resolve() != Path.home().resolve()
    assert Path(home).resolve() != Path(record["cwd"]).resolve()


def test_no_tool_may_run(stand_in: StandIn) -> None:
    stand_in.plan(stdout=result_line())

    stand_in.writer().write(KEYWORD, PAGES)

    settings = json.loads(stand_in.record()["files"]["settings.json"])
    assert settings == {
        "permissions": {
            "deny": [
                "*",
                "Read",
                "Edit",
                "Write",
                "Shell",
                "WebFetch",
                "WebSearch",
                "mcp__*",
            ],
            "disableBypass": "disable",
        },
        # Without a matcher, so that it refuses every tool.
        "hooks": {"PreToolUse": [{"hooks": [{"type": "command", "command": "exit 2"}]}]},
        "tasteLearning": False,
    }


def test_the_clis_other_files(stand_in: StandIn) -> None:
    stand_in.plan(stdout=result_line())

    stand_in.writer().write(KEYWORD, PAGES)

    files = stand_in.record()["files"]
    assert set(files) == {"settings.json", "config.json", "AGENTS.md"}
    assert json.loads(files["config.json"]) == {"tasteLearning": False, "artifactsEnabled": False}
    assert files["AGENTS.md"].startswith(INSTRUCTIONS)
    assert "Use no tools." in files["AGENTS.md"]


def test_the_keyword_and_the_pages_arrive_whole_on_stdin(stand_in: StandIn) -> None:
    long_text = "Đường " * 20_000
    pages = [*PAGES, Page("Trang dài", "https://two.example.test/b", long_text[:100_000])]
    stand_in.plan(stdout=result_line())

    stand_in.writer().write(KEYWORD, pages)

    assert json.loads(stand_in.record()["stdin"]) == {
        "keyword": KEYWORD,
        "pages": [
            {"number": 1, "title": "Trang một", "text": PAGE_TEXT},
            {"number": 2, "title": "Trang dài", "text": long_text[:100_000]},
        ],
    }


def test_a_lone_surrogate_on_a_page_is_replaced(stand_in: StandIn) -> None:
    stand_in.plan(stdout=result_line())

    stand_in.writer().write(KEYWORD, [Page("Trang", "https://one.example.test/a", "a\ud800b")])

    assert json.loads(stand_in.record()["stdin"])["pages"][0]["text"] == "a?b"


def test_a_success_leaves_nothing_behind(stand_in: StandIn) -> None:
    stand_in.plan(stdout=result_line())

    draft = stand_in.writer().write(KEYWORD, PAGES)

    # The input tokens include the cached ones. The model is the requested one.
    assert draft == Draft("Một định nghĩa.", [2, 1], MODEL, 132, 30)
    assert_nothing_is_left(stand_in.record())


@pytest.mark.parametrize(
    ("output", "padding", "definition"),
    [
        (result_line(finalText=f"```json\n{ANSWER}\n```"), 0, "Một định nghĩa."),
        (
            '{"type": "start"}\n{"type": "text", "text": "x"}\n' + result_line() + "\n",
            0,
            "Một định nghĩa.",
        ),
        (
            result_line(finalText='{"definition": "Một\u2028câu.", "source_numbers": [2, 1]}'),
            0,
            "Một\u2028câu.",
        ),
        (result_line(), 3_000_000, "Một định nghĩa."),
    ],
    ids=["a code fence", "after event lines", "U+2028 in the text", "after more than 1 MB"],
)
def test_the_answer_is_found(stand_in: StandIn, output: str, padding: int, definition: str) -> None:
    stand_in.plan(stdout=output, padding=padding)

    draft = stand_in.writer().write(KEYWORD, PAGES)

    assert (draft.definition, draft.source_numbers) == (definition, [2, 1])


@pytest.mark.parametrize(
    ("usage", "input_tokens", "output_tokens"),
    [
        (None, 0, 0),
        ("much", 0, 0),
        ({**USAGE, "inputTokens": "120"}, 0, 30),
        ({**USAGE, "cacheReadTokens": 1.5, "outputTokens": True}, 0, 0),
        ({"inputTokens": 120, "outputTokens": 30}, 0, 30),
    ],
    ids=["no usage", "no object", "a text", "a float and a boolean", "a missing count"],
)
def test_odd_token_counts_become_zero(
    stand_in: StandIn, usage: object, input_tokens: int, output_tokens: int
) -> None:
    stand_in.plan(stdout=result_line(usage=usage))

    draft = stand_in.writer().write(KEYWORD, PAGES)

    assert (draft.input_tokens, draft.output_tokens) == (input_tokens, output_tokens)


@pytest.mark.parametrize(
    "final_text", [ECHO, None, 5], ids=["no JSON", "no final text", "a number"]
)
def test_a_success_without_a_readable_answer_may_pass(
    stand_in: StandIn, final_text: object
) -> None:
    # What the CLI printed beside it does not count.
    stand_in.plan(stdout=result_line(finalText=final_text), stderr=DECLINED)

    assert_means(stand_in, WriterUnavailable, "UnreadableAnswer")


@pytest.mark.parametrize(
    ("status", "error", "cause"),
    [
        (3, WriterBlocked, "NotSignedIn"),
        (6, WriterUnavailable, "Network"),
        (7, WriterUnavailable, "ServerError"),
        (8, WriterUnavailable, "ToolUse"),
        (9, WriterUnavailable, "NoAnswer"),
        (10, WriterBlocked, "NoCredit"),
        (11, WriterBlocked, "CliTooOld"),
        (127, WriterBlocked, "CliNotFound"),
    ],
)
def test_a_status_that_says_enough_ignores_the_text(
    stand_in: StandIn, status: int, error: type[ServiceError], cause: str
) -> None:
    message = f"{ECHO}. upstream_refused, upgrade_required, unknown model, usage limit"
    stand_in.plan(stdout=error_line(message), stderr=message, exit=status)

    assert_means(stand_in, error, cause)

    assert_nothing_is_left(stand_in.record())


# What leaves the text to decide, and what it means when the text says nothing.
UNCLEAR: list[tuple[dict[str, int], type[ServiceError], str]] = [
    ({"exit": 0}, WriterUnavailable, "exit 0"),
    ({"exit": 1}, WriterUnavailable, "exit 1"),
    ({"exit": 4}, WriterRejected, "exit 4"),
    ({"exit": 5}, WriterLimited, "RateLimit"),
    ({"exit": 130}, WriterUnavailable, "exit 130"),
    ({"signal": signal.SIGKILL}, WriterUnavailable, f"exit {-signal.SIGKILL}"),
]
UNCLEAR_IDS = ["exit 0", "exit 1", "exit 4", "exit 5", "exit 130", "a signal"]


@pytest.mark.parametrize(("end", "error", "cause"), UNCLEAR, ids=UNCLEAR_IDS)
def test_without_a_known_phrase_the_status_decides(
    stand_in: StandIn, end: dict[str, int], error: type[ServiceError], cause: str
) -> None:
    stand_in.plan(stdout=error_line(ECHO), stderr=ECHO, **end)

    assert_means(stand_in, error, cause)


@pytest.mark.parametrize("end", [end for end, _, _ in UNCLEAR], ids=UNCLEAR_IDS)
def test_an_unclear_status_reads_the_text(stand_in: StandIn, end: dict[str, int]) -> None:
    stand_in.plan(stdout=error_line(f"{ECHO}. Upgrade_Required."), **end)

    assert_means(stand_in, WriterBlocked, "upgrade_required")


def test_a_bare_exit_4_rejects_its_keyword_and_blocks_nothing(stand_in: StandIn) -> None:
    stand_in.plan(stderr=ECHO, exit=4)

    raised = failure(stand_in.writer())

    # A rejection fails this keyword only. A block would hold up the queue.
    assert type(raised) is WriterRejected
    assert raised.cause == "exit 4"


@pytest.mark.parametrize(
    ("output", "cause"),
    [
        (ECHO, "exit 0"),
        (f"{result_line()}\n{ECHO}", "exit 0"),
        (result_line(subtype="error"), "exit 0"),
    ],
    ids=["no result line", "a result that is not the last line", "a result that is no success"],
)
def test_an_exit_0_without_a_successful_result_may_pass(
    stand_in: StandIn, output: str, cause: str
) -> None:
    stand_in.plan(stdout=output)

    assert_means(stand_in, WriterUnavailable, cause)


@pytest.mark.parametrize("error", [..., None, 5], ids=["no error", "null", "a number"])
def test_the_clis_refusal_is_read_from_stderr(stand_in: StandIn, error: object) -> None:
    changes: dict[str, object] = {"stopReason": "end_turn", "finalText": ""}
    if error is not ...:
        changes["error"] = error
    stand_in.plan(stdout=result_line(**changes), stderr=f"{DECLINED}\n{ECHO}", exit=1)

    assert_means(stand_in, WriterRefused, "refusal")


# A phrase that the CLI prints, and what it means.
PHRASES: list[tuple[str, type[ServiceError], str]] = [
    *((code, WriterRefused, code) for code in REFUSAL_CODES),
    *((code, WriterBlocked, code) for code in ACCOUNT_CODES),
    ("needs Node.js", WriterBlocked, "NodeTooOld"),
    ("unknown model", WriterBlocked, "UnknownModel"),
    ("no longer available", WriterBlocked, "UnknownModel"),
    ("model declined this request", WriterRefused, "refusal"),
    ("model_not_in_plan", WriterBlocked, "ModelNotInPlan"),
    ("not in plan", WriterBlocked, "ModelNotInPlan"),
    ("usage_exceeded", WriterBlocked, "UsageLimit"),
    ("spend cap", WriterBlocked, "UsageLimit"),
    ("spend limit", WriterBlocked, "UsageLimit"),
    ("spending limit", WriterBlocked, "UsageLimit"),
    ("zero data retention", WriterBlocked, "NoZeroRetention"),
    *(
        (word, WriterBlocked, f"AccountProblem: {word}")
        for word in (
            "unsupported model",
            "session id",
            "usage limit",
            "upgrade",
            "region",
            "credit",
        )
    ),
]


@pytest.mark.parametrize(("phrase", "error", "cause"), PHRASES)
def test_what_a_phrase_means(
    stand_in: StandIn, phrase: str, error: type[ServiceError], cause: str
) -> None:
    stand_in.plan(stdout=error_line(f"{ECHO}. {phrase.upper()}."), exit=1)

    assert_means(stand_in, error, cause)


@pytest.mark.parametrize("phrase", [phrase for phrase, _, _ in PHRASES])
def test_a_phrase_that_we_sent_is_ignored(stand_in: StandIn, phrase: str) -> None:
    keyword = f"bí mật {phrase.lower()} nào"
    stand_in.plan(stdout=error_line(f"{ECHO}. {phrase.upper()}."), exit=1)

    assert_means(stand_in, WriterUnavailable, "exit 1", keyword=keyword)


@pytest.mark.parametrize(
    ("status", "error", "cause"),
    [(4, WriterRejected, "exit 4"), (5, WriterLimited, "RateLimit")],
)
def test_a_phrase_that_we_sent_leaves_the_status_to_decide(
    stand_in: StandIn, status: int, error: type[ServiceError], cause: str
) -> None:
    stand_in.plan(stdout=error_line(f"{ECHO}. Usage limit."), exit=status)

    assert_means(stand_in, error, cause, keyword="bí mật usage limit nào")


# One phrase of each rule, the first rule first.
ORDER: list[tuple[str, type[ServiceError], str]] = [
    ("upstream_refused", WriterRefused, "upstream_refused"),
    ("upgrade_required", WriterBlocked, "upgrade_required"),
    ("needs node.js", WriterBlocked, "NodeTooOld"),
    ("unknown model", WriterBlocked, "UnknownModel"),
    ("model declined this request", WriterRefused, "refusal"),
    ("not in plan", WriterBlocked, "ModelNotInPlan"),
    ("spend cap", WriterBlocked, "UsageLimit"),
    ("zero data retention", WriterBlocked, "NoZeroRetention"),
    ("usage limit", WriterBlocked, "AccountProblem: usage limit"),
]


@pytest.mark.parametrize("first", range(len(ORDER) - 1), ids=[row[0] for row in ORDER[:-1]])
def test_of_several_phrases_the_first_rule_wins(stand_in: StandIn, first: int) -> None:
    # The message has them in the opposite order.
    message = ". ".join(phrase for phrase, _, _ in reversed(ORDER[first:]))
    _, error, cause = ORDER[first]
    stand_in.plan(stdout=error_line(f"{ECHO}. {message}."), exit=5)

    assert_means(stand_in, error, cause)


@pytest.mark.parametrize(
    "output",
    [
        {"stderr": f"{ECHO} upgrade"},
        {"stdout": f"{ECHO}\n  upgrade\n"},
        {"stdout": error_line("upgrade"), "stderr": ECHO},
    ],
    ids=["on stderr", "on a plain line of stdout", "in the result"],
)
def test_where_an_error_is_read(stand_in: StandIn, output: dict[str, str]) -> None:
    stand_in.plan(**output, exit=1)

    assert_means(stand_in, WriterBlocked, "AccountProblem: upgrade")


@pytest.mark.parametrize(
    ("output", "stderr"),
    [
        ('{"type": "text", "text": "credit"}', ECHO),
        ('  {"type": "text", "text": "credit"}', ECHO),
        # With a result that has an error, only that counts.
        (error_line(ECHO), "credit"),
    ],
    ids=["an event line", "an indented event line", "stderr beside a result"],
)
def test_what_is_not_read_as_an_error(stand_in: StandIn, output: str, stderr: str) -> None:
    stand_in.plan(stdout=output, stderr=stderr, exit=1)

    assert_means(stand_in, WriterUnavailable, "exit 1")


def retry_line(error: str, kind: str = "api_retry", **fields: object) -> str:
    """An event of the CLI while it waits to try again."""
    event = {"type": kind, "error": error, **fields}
    return json.dumps({"type": "event", "event": event}, ensure_ascii=False)


@pytest.mark.parametrize(
    ("lines", "error", "cause"),
    [
        ([retry_line(LIMITED)], WriterLimited, "RateLimit"),
        ([retry_line(OVERLOADED), retry_line(LIMITED)], WriterLimited, "RateLimit"),
        ([retry_line(LIMITED), retry_line(OVERLOADED)], WriterUnavailable, "TimeoutError"),
        ([retry_line(LIMITED)[:-2]], WriterUnavailable, "TimeoutError"),
        (
            [retry_line(LIMITED, kind="api_error", name="api_retry")],
            WriterUnavailable,
            "TimeoutError",
        ),
        (
            [retry_line("", kind="text", text=retry_line(LIMITED))],
            WriterUnavailable,
            "TimeoutError",
        ),
    ],
    ids=[
        "a rate limit",
        "a rate limit after an overload",
        "an overload after a rate limit",
        "a broken line",
        "another event",
        "a text that quotes such an event",
    ],
)
def test_what_a_timeout_means(
    stand_in: StandIn, lines: list[str], error: type[ServiceError], cause: str
) -> None:
    # The CLI tries again for longer than the limit, so only its events tell why.
    stand_in.plan(stdout="".join(f"{line}\n" for line in lines), stderr=ECHO, sleep=30)

    raised = failure(stand_in.writer(timeout=SHORT))

    assert (type(raised), raised.cause) == (error, cause)
    assert_nothing_is_left(stand_in.record())


@pytest.mark.parametrize(
    ("content", "mode"),
    [(None, 0), (b"#!/bin/sh\nexit 0\n", 0o644), (b"\x00\x01junk", 0o755)],
    ids=["missing", "not executable", "an invalid format"],
)
def test_a_command_that_cannot_start_blocks(
    tmp_path: Path, content: bytes | None, mode: int
) -> None:
    command = tmp_path / "broken"
    if content is not None:
        command.write_bytes(content)
        command.chmod(mode)

    raised = failure(CommandCodeCliWriter(KEY, MODEL, str(command)))

    assert (type(raised), raised.cause) == (WriterBlocked, "CliNotFound")


def failing_start(monkeypatch: pytest.MonkeyPatch, number: int) -> ServiceError:
    def start(*args: object, **kwargs: object) -> None:
        raise OSError(number, ECHO)

    monkeypatch.setattr(subprocess, "Popen", start)
    return failure(CommandCodeCliWriter(KEY, MODEL))


@pytest.mark.parametrize(
    "number", [errno.ENOENT, errno.EACCES, errno.EPERM, errno.ENOEXEC], ids=errno.errorcode.get
)
def test_a_start_that_finds_no_command_blocks(monkeypatch: pytest.MonkeyPatch, number: int) -> None:
    raised = failing_start(monkeypatch, number)

    assert (type(raised), raised.cause) == (WriterBlocked, "CliNotFound")


@pytest.mark.parametrize(
    ("number", "cause"),
    [(errno.EAGAIN, "BlockingIOError"), (errno.ENOMEM, "OSError"), (errno.EMFILE, "OSError")],
)
def test_another_failure_to_start_may_pass(
    monkeypatch: pytest.MonkeyPatch, number: int, cause: str
) -> None:
    raised = failing_start(monkeypatch, number)

    assert (type(raised), raised.cause) == (WriterUnavailable, cause)


@pytest.mark.parametrize(
    "plan",
    [{}, {"child": True}, {"child": True, "ignore_term": True}],
    ids=["alone", "with a child", "that ignores SIGTERM"],
)
def test_a_program_that_hangs_is_killed_at_the_limit(
    stand_in: StandIn, plan: dict[str, bool]
) -> None:
    stand_in.plan(stdout=ECHO, sleep=30, **plan)
    started = time.monotonic()

    raised = failure(stand_in.writer(timeout=SHORT))

    assert time.monotonic() - started < SHORT + 1.5
    assert (type(raised), raised.cause) == (WriterUnavailable, "TimeoutError")
    record = stand_in.record()
    assert len(record["pids"]) == (2 if plan else 1)
    assert_nothing_is_left(record)


def test_a_child_left_behind_does_not_block_and_is_killed(stand_in: StandIn) -> None:
    stand_in.plan(stdout=result_line(), child=True)
    started = time.monotonic()

    draft = stand_in.writer().write(KEYWORD, PAGES)

    assert time.monotonic() - started < 3
    assert draft.definition == "Một định nghĩa."
    record = stand_in.record()
    assert len(record["pids"]) == 2
    assert_nothing_is_left(record)


def test_a_worker_that_exits_during_a_call_leaves_nothing_behind(stand_in: StandIn) -> None:
    stand_in.plan(child=True, sleep=30)
    # The call is in a daemon thread, as in the worker, and the process ends once it is under way.
    script = f"""
import pathlib, threading, time
from app.worker.commandcode_cli import CommandCodeCliWriter

writer = CommandCodeCliWriter("key", "model", {str(stand_in.command)!r}, 20)
threading.Thread(target=writer.write, args=("keyword", []), daemon=True).start()
deadline = time.monotonic() + 5
while not pathlib.Path({str(stand_in.directory / "record.json")!r}).exists():
    assert time.monotonic() < deadline
    time.sleep(0.01)
"""

    subprocess.run([sys.executable, "-c", script], cwd=BE_DIR, check=True, timeout=15)

    assert_nothing_is_left(stand_in.record())


def test_each_name_builds_its_writer() -> None:
    assert list(WRITERS) == ["commandcode-cli", "commandcode-api"]
    assert type(WRITERS["commandcode-cli"](KEY, MODEL)) is CommandCodeCliWriter
    assert type(WRITERS["commandcode-api"](KEY, MODEL)) is CommandCodeWriter


def test_the_cli_is_found_on_the_path_and_gets_the_key_and_the_model(
    stand_in: StandIn, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Only the stand-in is on the path.
    monkeypatch.setenv("PATH", str(stand_in.directory))
    stand_in.plan(stdout=result_line())

    WRITERS["commandcode-cli"](KEY, "a-model").write(KEYWORD, PAGES)

    record = stand_in.record()
    assert record["argv"][-2:] == ["-m", "a-model"]
    assert record["env"]["COMMAND_CODE_API_KEY"] == KEY
