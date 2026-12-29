"""Write a definition with the Command Code CLI: https://commandcode.ai/docs

The CLI is a coding agent, and it reads pages that anyone can have written. So each call runs it
without tools, in an empty directory, with a home and an environment of its own.
"""

import errno
import json
import os
import re
import signal
import subprocess
import tempfile
import weakref
from contextlib import suppress
from pathlib import Path
from typing import IO, Any

from app.worker.search import Page, ServiceError
from app.worker.writer import (
    ACCOUNT_CODES,
    ACCOUNT_WORDS,
    INSTRUCTIONS,
    REFUSAL_CODES,
    TIMEOUT_SECONDS,
    Draft,
    WriterBlocked,
    WriterLimited,
    WriterRefused,
    WriterRejected,
    WriterUnavailable,
    as_data,
    find_phrase,
    read_answer,
)

# The most that is read of each output. The result is at the end.
MAX_OUTPUT_BYTES = 1024 * 1024
# How long to wait for a killed process to be gone.
KILL_SECONDS = 1.0

_OPTIONS = (
    "-p",
    *("--output-format", "json"),
    "--no-session",
    "--skip-onboarding",
    "--safe-mode",
    "--no-skills",
    "--no-auto-update",
    *("--permission-mode", "dont-ask"),
    *("--max-turns", "1"),
)

# The files in the CLI's own directory. It adds AGENTS.md to its system prompt.
_CLI_FILES = {
    "settings.json": json.dumps(
        {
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
            # Refuses every tool call. The deny rules do not cover `agent`, which starts a
            # sub-agent.
            "hooks": {"PreToolUse": [{"hooks": [{"type": "command", "command": "exit 2"}]}]},
            "tasteLearning": False,
        }
    ),
    "config.json": json.dumps({"tasteLearning": False, "artifactsEnabled": False}),
    "AGENTS.md": f"{INSTRUCTIONS}\n\nThis is not a coding task. Use no tools.\n",
}

# By exit status. For a status in `_UNCLEAR`, or one that is not here, the error text comes first.
_FAILURES: dict[int, tuple[type[ServiceError], str]] = {
    3: (WriterBlocked, "NotSignedIn"),
    # Most of what the service forbids. Not blocked: one keyword that it always forbids could then
    # hold up the queue for ever.
    4: (WriterRejected, "exit 4"),
    5: (WriterLimited, "RateLimit"),
    6: (WriterUnavailable, "Network"),
    7: (WriterUnavailable, "ServerError"),
    8: (WriterUnavailable, "ToolUse"),
    9: (WriterUnavailable, "NoAnswer"),
    10: (WriterBlocked, "NoCredit"),
    11: (WriterBlocked, "CliTooOld"),
    # `env` ends with this when it cannot find Node.
    127: (WriterBlocked, "CliNotFound"),
}
_UNCLEAR = frozenset({4, 5})

# What the CLI's own messages say, in lowercase. The first match counts.
_PHRASES: tuple[tuple[tuple[str, ...], type[ServiceError], str], ...] = (
    (("needs node.js",), WriterBlocked, "NodeTooOld"),
    (("unknown model", "no longer available"), WriterBlocked, "UnknownModel"),
    (("model declined this request",), WriterRefused, "refusal"),
    (("model_not_in_plan", "not in plan"), WriterBlocked, "ModelNotInPlan"),
    (
        ("usage_exceeded", "spend cap", "spend limit", "spending limit"),
        WriterBlocked,
        "UsageLimit",
    ),
    (("zero data retention",), WriterBlocked, "NoZeroRetention"),
)

_NOT_A_COMMAND = frozenset({errno.ENOENT, errno.EACCES, errno.EPERM, errno.ENOEXEC})
# How an error of the service starts, such as "POST /v1/generate → 429 error: ...".
_RATE_LIMITED = re.compile(r"[A-Z]+ \S+ → 429\b")


class CommandCodeCliWriter:
    def __init__(
        self,
        api_key: str,
        model: str,
        command: str = "command-code",
        timeout: float = TIMEOUT_SECONDS,
    ) -> None:
        self._api_key = api_key
        self._model = model
        self._command = command
        self._timeout = timeout

    def write(self, keyword: str, pages: list[Page]) -> Draft:
        sent = as_data(keyword, pages)
        failure: ServiceError
        try:
            status, stdout, stderr = self._run(sent)
        except OSError as error:
            failure = WriterUnavailable(type(error).__name__)
        else:
            if status is None:
                raise _error_for_timeout(stdout)
            result = _find_result(stdout)
            if status == 0 and result is not None and result.get("subtype") == "success":
                return _read_draft(result, self._model)
            raise _error_for(status, _error_text(result, stdout, stderr), sent)
        # Raised outside the except block, so that no error with the call in it is chained.
        raise failure

    def _run(self, sent: str) -> tuple[int | None, str, str]:
        """Return the exit status, or None after a timeout, and the ends of both outputs."""
        with (
            # Files without a name instead of pipes: a process left behind can hold a pipe open and
            # block whoever reads it, and these are gone even if the worker is killed.
            tempfile.TemporaryFile() as stdin,
            tempfile.TemporaryFile() as stdout,
            tempfile.TemporaryFile() as stderr,
            tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as directory,
        ):
            # A page can hold half of a character pair, which has no UTF-8 form.
            stdin.write(sent.encode(errors="replace"))
            stdin.seek(0)
            home, work = Path(directory, "home"), Path(directory, "work")
            work.mkdir()
            cli_directory = home / ".commandcode"
            cli_directory.mkdir(parents=True)
            for name, content in _CLI_FILES.items():
                (cli_directory / name).write_text(content, encoding="utf-8")
            process = self._start(home, work, stdin, stdout, stderr)
            # Also runs when the worker exits before this call has ended.
            kill = weakref.finalize(process, _kill_group, process.pid)
            status: int | None
            try:
                status = process.wait(self._timeout)
            except subprocess.TimeoutExpired:
                status = None
            finally:
                # Also after a normal end, for anything that the CLI started and left behind.
                kill()
                with suppress(subprocess.TimeoutExpired):
                    process.wait(KILL_SECONDS)
            return status, _read_end(stdout), _read_end(stderr)

    def _start(
        self, home: Path, work: Path, stdin: IO[bytes], stdout: IO[bytes], stderr: IO[bytes]
    ) -> subprocess.Popen[bytes]:
        try:
            return subprocess.Popen(
                [self._command, *_OPTIONS, "-m", self._model],
                stdin=stdin,
                stdout=stdout,
                stderr=stderr,
                cwd=work,
                # Nothing else of the worker's environment, which can hold other keys.
                env={
                    "PATH": os.environ.get("PATH", os.defpath),
                    "HOME": str(home),
                    "TMPDIR": str(work),
                    "LANG": "en_US.UTF-8",
                    "COMMAND_CODE_API_KEY": self._api_key,
                    # Asks for zero data retention.
                    "CMD_ZDR": "1",
                    "DO_NOT_TRACK": "1",
                    "COMMANDCODE_SKIP_UPDATES": "1",
                    "CMD_DISABLE_NOTICES": "1",
                },
                # Its own process group, so that its children can be killed with it.
                start_new_session=True,
            )
        except OSError as error:
            if error.errno not in _NOT_A_COMMAND:
                raise
        raise WriterBlocked("CliNotFound")


def _kill_group(group: int) -> None:
    # macOS answers with a permission error when only ended processes are left.
    with suppress(ProcessLookupError, PermissionError):
        os.killpg(group, signal.SIGKILL)


def _read_end(file: IO[bytes]) -> str:
    size = file.seek(0, os.SEEK_END)
    file.seek(max(0, size - MAX_OUTPUT_BYTES))
    return file.read(MAX_OUTPUT_BYTES).decode(errors="replace")


def _find_result(stdout: str) -> dict[str, Any] | None:
    """Return the last line if it is the CLI's result."""
    # Not `splitlines`, which also splits at characters that JSON allows inside a text.
    line = stdout.strip().rpartition("\n")[2]
    try:
        result = json.loads(line)
    except ValueError, RecursionError:
        return None
    return result if isinstance(result, dict) and result.get("type") == "result" else None


def _error_for_timeout(stdout: str) -> ServiceError:
    """Tell a rate limit from a slow answer: the CLI tries again for longer than our limit."""
    for line in reversed(stdout.split("\n")):
        # Cheaper than reading every line, some of which hold the whole request.
        if '"api_retry"' not in line:
            continue
        try:
            entry = json.loads(line)
        except ValueError, RecursionError:
            continue
        event = entry.get("event") if isinstance(entry, dict) else None
        if isinstance(event, dict) and event.get("type") == "api_retry":
            error = event.get("error")
            if isinstance(error, str) and _RATE_LIMITED.match(error):
                return WriterLimited("RateLimit")
            break
    return WriterUnavailable("TimeoutError")


def _error_text(result: dict[str, Any] | None, stdout: str, stderr: str) -> str:
    if result is not None:
        error = result.get("error")
        # A refusal by the model has a result without an error, and is named only on stderr.
        return error if isinstance(error, str) else stderr
    # Without the CLI's event lines: they hold our request and what the model wrote, not errors.
    lines = [line for line in stdout.split("\n") if not line.lstrip().startswith("{")]
    return "\n".join([stderr, *lines])


def _error_for(status: int, text: str, sent: str) -> ServiceError:
    """Choose the error. Its cause is always one of our own words, never the CLI's text."""
    if status not in _FAILURES or status in _UNCLEAR:
        if code := find_phrase(text, REFUSAL_CODES, sent):
            return WriterRefused(code)
        if code := find_phrase(text, ACCOUNT_CODES, sent):
            return WriterBlocked(code)
        for phrases, error, cause in _PHRASES:
            if find_phrase(text, phrases, sent):
                return error(cause)
        if phrase := find_phrase(text, ACCOUNT_WORDS, sent):
            return WriterBlocked(f"AccountProblem: {phrase}")
    error, cause = _FAILURES.get(status, (WriterUnavailable, f"exit {status}"))
    return error(cause)


def _read_draft(result: dict[str, Any], model: str) -> Draft:
    text = result.get("finalText")
    answer = read_answer(text) if isinstance(text, str) else None
    if answer is None:
        raise WriterUnavailable("UnreadableAnswer")
    return Draft(
        definition=answer.definition,
        source_numbers=answer.source_numbers,
        # The CLI does not say which model answered.
        model=model,
        input_tokens=_sum_tokens(result, "inputTokens", "cacheReadTokens", "cacheWriteTokens"),
        output_tokens=_sum_tokens(result, "outputTokens"),
    )


def _sum_tokens(result: dict[str, Any], *names: str) -> int:
    """Add up the counts, or return 0 if one is odd: they only serve the comparison of models."""
    usage = result.get("usage")
    counts: list[Any] = [usage.get(name) if isinstance(usage, dict) else None for name in names]
    # Not `isinstance`, which also accepts a boolean.
    return sum(counts) if all(type(count) is int for count in counts) else 0
