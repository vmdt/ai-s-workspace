#!/usr/bin/env python3
"""Enforce the fable-opus-orchestrator skill: the root thread must delegate
repository reads, implementation, builds, tests, and lint to a subagent instead
of calling those tools itself.

The session is armed at SessionStart, so the guards are active from the first
turn; the Skill hook re-arms as a fallback when SessionStart could not write the
marker. Arming and the guards are both scoped to the session's scratchpad
directory, which Claude Code hands to every hook invocation and is unique per
session.

PreToolUse payloads carry no model field, so a guard cannot tell whether the
root is Fable, Opus or Sonnet; SessionStart may carry one but Claude Code
does not always include it. Arming is therefore unconditional, and the only
signal the guards use is whether a tool call carries agent_id/agent_type
(subagent) or not (root thread).
"""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Iterable

ARMED_SKILL_NAMES = {"fable-opus-orchestrator"}
GUARDED_EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
GUARDED_READ_TOOLS = {"Read", "Grep", "Glob"}
EDIT_PATH_KEYS = ("file_path", "notebook_path", "path")
READ_PATH_KEYS = ("file_path", "path")
# Application source. Update this, SKILL.md and AGENTS.md together when a source directory is added.
SOURCE_PREFIXES = (("fe",), ("be",))
SOURCE_NAMES = "fe/ or be/"
GLOBAL_READ_ROOTS = (Path.home() / ".claude",)
MARKER_NAME = ".fable-opus-armed"
# When each subagent last stopped; an agent idle past the prompt-cache lifetime is not continued.
AGENT_STOPS_NAME = ".fable-opus-agent-stops.json"
AGENT_IDLE_LIMIT_SECONDS = 3600
# The only agent type that may search the source directories (Grep, Glob).
EXPLORER_AGENT = "haiku-xhigh"
SKILL_REFERENCE = ".claude/skills/fable-opus-orchestrator/SKILL.md"
# Effort-tier agent types in .claude/agents/ and the model each pins; test_hook checks the files.
AGENT_TIERS = {
    "haiku-xhigh": "haiku",
    "sonnet-high": "sonnet",
    "opus-medium": "opus",
}
# A fork inherits the root's model and effort; web-fetch only reads public pages.
UNTIERED_AGENTS = {"fork", "web-fetch"}

SESSION_START_CONTEXT = (
    "This repository is orchestrated work. Before the first search, read or edit of application "
    f"source ({SOURCE_NAMES}), invoke the fable-opus-orchestrator skill on its own, then delegate: "
    "exploration and gate runs to haiku-xhigh (model haiku); implementation of a decided design up "
    "to about 10 files, tests and per-task review to sonnet-high (model sonnet); only big or hard "
    "work to opus-medium (model opus). Set both subagent_type and model on every dispatch. The root "
    "keeps architecture, decomposition and acceptance, and may read and edit everything outside "
    "those directories, such as docs/, AGENTS.md, Makefile and .claude/, so work on docs or configuration "
    "needs no delegation. Hooks deny the root thread: Read, Grep, Glob, Edit, Write and NotebookEdit "
    "in those directories; an unscoped Grep or Glob; shell searches, listings and file readers that "
    "reach them; and build, test and lint commands. Only haiku-xhigh may search or list those "
    "directories; other subagents Read only files that their brief or haiku-xhigh names. Do not "
    f"bypass the hooks with another reader or writer. See {SKILL_REFERENCE}."
)

# A build, test or lint command counts only at command position: the start of a line or after
# a shell separator (; & | ( `), optionally behind VAR=value assignments. Heredoc bodies and
# quoted strings are removed first, so text that only mentions a command -- a commit message,
# an echo, a grep pattern -- is not mistaken for running it.
HEREDOC_RE = re.compile(
    r"<<-?[ \t]*(['\"]?)(\w+)\1([^\n]*)\n.*?^[ \t]*\2[ \t]*$", re.DOTALL | re.MULTILINE
)
QUOTED_RE = re.compile(r"'[^']*'|\"(?:\\.|[^\"\\])*\"")
BUILD_TEST_LINT_RE = re.compile(
    r"(?:^|[;&|(`])\s*(?:\w+=\S*\s+)*"
    r"(?:npm\s+(?:--prefix\s+\S+\s+)?(?:run\s+(?:-\S+\s+)*(?:build|typecheck|lint|test|check)|test|t)"
    r"|npx\s+(?:-\S+\s+)*(?:vitest|tsc|eslint|openapi-typescript|playwright\s+test|next\s+build)"
    r"|vitest"
    r"|make\s+(?:-\S+\s+)*check"
    r"|(?:uv\s+run\s+(?:--directory\s+\S+\s+|-\S+\s+)*(?:python\s+-m\s+)?)?(?:pytest|ruff|mypy))\b",
    re.IGNORECASE | re.MULTILINE,
)


def _hook_output(event: str, *, context: str = "", reason: str = "") -> dict[str, Any]:
    result: dict[str, Any] = {"hookEventName": event}
    if context:
        result["additionalContext"] = context
    if reason:
        result.update(permissionDecision="deny", permissionDecisionReason=reason)
    return {"hookSpecificOutput": result}


def _marker_path(payload: dict[str, Any]) -> Path | None:
    scratchpad_dir = payload.get("scratchpad_dir")
    if not isinstance(scratchpad_dir, str) or not scratchpad_dir.strip():
        return None
    return Path(scratchpad_dir) / MARKER_NAME


def _arm(payload: dict[str, Any]) -> None:
    marker = _marker_path(payload)
    if marker is None:
        return
    try:
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.touch(exist_ok=True)
    except OSError:
        pass


def _is_root_call(payload: dict[str, Any]) -> bool:
    return payload.get("agent_id") is None and payload.get("agent_type") is None


def _repo_root(cwd: str) -> Path | None:
    try:
        result = subprocess.run(
            ["git", "-C", cwd, "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=3,
            shell=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0 or not result.stdout.strip():
        return None
    try:
        return Path(result.stdout.strip()).resolve()
    except OSError:
        return None


def _tool_paths(tool_input: dict[str, Any], keys: tuple[str, ...]) -> list[str]:
    return [
        value.strip()
        for key in keys
        if isinstance(value := tool_input.get(key), str) and value.strip()
    ]


def _exists(path: Path) -> bool:
    try:
        return path.exists()
    except (OSError, ValueError):
        return False


def _candidate_parts(path: str, cwd: Path, root: Path) -> list[list[str]]:
    """Repo-relative, casefolded path components for each way `path` can resolve."""
    raw = Path(path)
    if raw.is_absolute():
        candidates = [raw]
    elif _exists(cwd / raw):
        # fe/ and be/ are short names: another directory may have its own.
        candidates = [cwd / raw]
    else:
        candidates = [cwd / raw, root / raw]
    resolved = []
    for candidate in candidates:
        try:
            resolved.append([part.casefold() for part in candidate.resolve().relative_to(root).parts])
        except (OSError, ValueError):
            continue
    return resolved


def _in_source_tree(path: str, cwd: Path, root: Path) -> bool:
    return any(
        tuple(parts[: len(prefix)]) == prefix
        for parts in _candidate_parts(path, cwd, root)
        for prefix in SOURCE_PREFIXES
    )


def _is_within(path: str, roots: Iterable[Path]) -> bool:
    """True when an absolute (or ~-prefixed) path resolves inside any of `roots`.

    A bare relative path never matches here -- it is interpreted against the
    repo only, never against home or the session scratchpad.
    """
    candidate = Path(path).expanduser()
    if not candidate.is_absolute():
        return False
    try:
        resolved = candidate.resolve()
    except OSError:
        return False
    for root in roots:
        try:
            resolved.relative_to(root.resolve())
        except (OSError, ValueError):
            continue
        return True
    return False


def _session_read_roots(payload: dict[str, Any]) -> tuple[Path, ...]:
    """The session's own Claude working directories: scratchpad and its session parent."""
    scratchpad_dir = payload.get("scratchpad_dir")
    if not isinstance(scratchpad_dir, str) or not scratchpad_dir.strip():
        return ()
    try:
        scratchpad = Path(scratchpad_dir).resolve()
    except OSError:
        return ()
    roots = (scratchpad, scratchpad.parent)
    return tuple(root for root in roots if root != root.parent)


def _path_is_blocked(
    path: str, cwd: Path, root: Path | None, session_roots: tuple[Path, ...]
) -> bool:
    if _is_within(path, GLOBAL_READ_ROOTS):
        return False
    if _is_within(path, session_roots):
        return False
    if root is None:
        # Can't confirm the path stays out of src/, so fail closed.
        return True
    return _in_source_tree(path, cwd, root)


def _read_is_blocked(payload: dict[str, Any]) -> bool:
    """True when this read call could reach a directory in SOURCE_PREFIXES.

    Fails closed: missing/invalid tool_input or cwd, or a call that names no
    path at all (an unscoped Grep/Glob would sweep those directories too), counts as blocked.
    """
    tool_input = payload.get("tool_input")
    cwd = payload.get("cwd")
    if not isinstance(tool_input, dict) or not isinstance(cwd, str) or not cwd.strip():
        return True
    paths = _tool_paths(tool_input, READ_PATH_KEYS)
    if not paths:
        return True
    root = _repo_root(cwd)
    cwd_path = Path(cwd)
    session_roots = _session_read_roots(payload)
    return any(_path_is_blocked(path, cwd_path, root, session_roots) for path in paths)


def _touches_application_source(payload: dict[str, Any]) -> bool:
    tool_input = payload.get("tool_input")
    cwd = payload.get("cwd")
    if not isinstance(tool_input, dict) or not isinstance(cwd, str) or not cwd.strip():
        return False
    paths = _tool_paths(tool_input, EDIT_PATH_KEYS)
    if not paths:
        return False
    root = _repo_root(cwd)
    if root is None:
        return False
    cwd_path = Path(cwd)
    return any(_in_source_tree(path, cwd_path, root) for path in paths)


def session_start(payload: dict[str, Any]) -> dict[str, Any]:
    _arm(payload)
    return _hook_output("SessionStart", context=SESSION_START_CONTEXT)


def skill_arm(payload: dict[str, Any]) -> dict[str, Any]:
    tool_input = payload.get("tool_input")
    skill_name = tool_input.get("skill") if isinstance(tool_input, dict) else None
    if skill_name in ARMED_SKILL_NAMES:
        _arm(payload)
    return {}


def guard_edit(payload: dict[str, Any]) -> dict[str, Any]:
    if payload.get("tool_name") not in GUARDED_EDIT_TOOLS:
        return {}
    if not _touches_application_source(payload):
        return {}
    return _guard(payload)


def guard_read(payload: dict[str, Any]) -> dict[str, Any]:
    """Deny reads and searches that could reach source, except by the explorer.

    The root may not Read, Grep or Glob the source directories at all. A subagent
    other than haiku-xhigh may Read a named file -- the Edit tool refuses a file the
    agent has not Read, and reviewers need the diffed files -- but may not search
    them with Grep or Glob: exploration goes to a haiku-xhigh subagent it dispatches.

    The root keeps architecture, decomposition and acceptance and may read
    anything in the repository or in Claude's own directories -- .claude/, the
    global ~/.claude configuration, the session scratchpad -- except the source
    directories in SOURCE_PREFIXES, which it reaches only through a subagent's report. An unscoped Grep or Glob (no path
    at all) is denied too, since it would sweep them along with everything else.
    This matches the scope guard_edit already enforces.
    """
    if payload.get("tool_name") not in GUARDED_READ_TOOLS:
        return {}
    if not _read_is_blocked(payload):
        return {}
    if not _is_root_call(payload):
        return _guard_subagent_search(payload)
    return _guard(
        payload,
        reason=(
            "fable-opus-orchestrator is active for this session: the root thread must not read "
            f"or search application source ({SOURCE_NAMES}), including an "
            "unscoped Grep or Glob with no path that would sweep them. Delegate the lookup to a "
            "haiku-xhigh explorer subagent via the Agent tool, or pass an explicit path outside those "
            f"directories (see {SKILL_REFERENCE})."
        ),
    )


def _guard_subagent_search(payload: dict[str, Any]) -> dict[str, Any]:
    if payload.get("tool_name") == "Read":
        return {}
    return _deny_unless_explorer(payload, SOURCE_SEARCH_REASON)

# Shell search guard. A search or listing command (or, for the root, a file reader) that
# names a source directory -- or a recursive one that would sweep the repository from its
# working directory -- counts as exploring source, which only haiku-xhigh may do.
SHELL_TOOLS = {"Bash", "PowerShell"}
SHELL_PUNCTUATION = "();<>|&`"
ALWAYS_RECURSIVE = {"rg", "ag", "ack", "fd", "fdfind", "find", "tree"}
FLAG_RECURSIVE = {"grep", "egrep", "fgrep", "ls", "dir", "gci", "get-childitem", "findstr"}
NEVER_RECURSIVE = {"select-string", "sls"}
STDIN_SEARCHERS = {"grep", "egrep", "fgrep", "rg", "ag", "ack", "findstr", "select-string", "sls"}
GIT_SEARCH_SUBCOMMANDS = {"grep", "ls-files", "ls-tree"}
ROOT_READERS = {"cat", "head", "tail", "less", "more", "sed", "awk", "type", "get-content", "gc"}
# Commands whose first operand is a pattern, unless a flag supplies it (or lists files instead).
PATTERN_FIRST = {"grep", "egrep", "fgrep", "rg", "ag", "ack", "git-grep"}
PATTERN_FLAG_RE = re.compile(r"-e.*|-[a-zA-Z]*[ef]|--(?:regexp|file|files)(?:=.*)?")
CD_COMMANDS = {"cd", "pushd", "set-location", "sl", "chdir"}
WRAPPERS = {"sudo", "command", "env", "xargs", "time", "nice", "exec"}
MSYS_DRIVE_RE = re.compile(r"^/([a-zA-Z])(?=/)")
GLOB_CHARS_RE = re.compile(r"[*?\[{]")


def _shell_lines(command: str) -> list[list[str]]:
    lines = []
    for line in HEREDOC_RE.sub(r"\3", command).splitlines():
        # shlex ends a quoted string at an escaped quote unless it is removed first.
        lexer = shlex.shlex(line.replace('\\"', ""), posix=False, punctuation_chars=SHELL_PUNCTUATION)
        lexer.whitespace_split = True
        try:
            lines.append(list(lexer))
        except ValueError:
            lines.append(line.split())
    return lines


def _segments(tokens: list[str]) -> Iterable[tuple[list[str], bool]]:
    """Yield (words, piped) per simple command; piped means stdin comes from a pipe."""
    words: list[str] = []
    piped = False
    for token in tokens:
        if token and all(char in SHELL_PUNCTUATION for char in token):
            if words:
                yield words, piped
            words, piped = [], token == "|"
            continue
        words.append(token)
    if words:
        yield words, piped


def _unquote(token: str) -> str:
    if len(token) >= 2 and token[0] == token[-1] and token[0] in "'\"":
        token = token[1:-1]
    return MSYS_DRIVE_RE.sub(lambda match: f"{match.group(1)}:", token) if os.name == "nt" else token


def _command_name(word: str) -> str:
    name = re.split(r"[\\/]", _unquote(word))[-1].casefold()
    return name[:-4] if name.endswith(".exe") else name


def _resolve(path: str, cwd: Path) -> Path | None:
    candidate = Path(path).expanduser()
    try:
        return (candidate if candidate.is_absolute() else cwd / candidate).resolve()
    except (OSError, ValueError):
        return None


def _sweeps_blocked_tree(path: Path, root: Path) -> bool:
    """True when `path` is a source directory or an ancestor of one."""
    targets = [root.joinpath(*prefix) for prefix in SOURCE_PREFIXES]
    return any(path == target or path in target.parents for target in targets)


def _inside_blocked_tree(path: Path, root: Path) -> bool:
    targets = [root.joinpath(*prefix) for prefix in SOURCE_PREFIXES]
    return any(path == target or target in path.parents for target in targets)


def _is_recursive(name: str, args: list[str]) -> bool:
    if name in ALWAYS_RECURSIVE:
        return True
    if name in NEVER_RECURSIVE or name not in FLAG_RECURSIVE:
        return False
    for arg in args:
        lowered = arg.casefold()
        if lowered in ("--recursive", "/s") or (len(lowered) > 1 and "-recurse".startswith(lowered)):
            return True
        if name in ("grep", "egrep", "fgrep") and re.fullmatch(r"-[a-zA-Z]*[rR][a-zA-Z]*", arg):
            return True
        if name == "ls" and re.fullmatch(r"-[a-zA-Z]*R[a-zA-Z]*", arg):
            return True
    return False


def _operands(name: str, args: list[str]) -> list[str]:
    """The arguments that can be paths.

    The source directories have short names (fe, be), so a search pattern or a
    find expression that contains one must not be mistaken for the directory.
    """
    if name == "find":
        end = next(
            (i for i, arg in enumerate(args) if arg[:1] in "-!" and arg not in ("-H", "-L", "-P")),
            len(args),
        )
        args = args[:end]
    if name in PATTERN_FIRST:
        args = [
            arg
            for previous, arg in zip(["", *args], args)
            if not re.fullmatch(r"-[a-zA-Z]*e|--regexp", previous)
        ]
    operands = [
        arg
        for arg in args
        if not arg.startswith("-")
        and not (name in ("findstr", "dir") and re.fullmatch(r"/[a-zA-Z?]", arg))
    ]
    if name in PATTERN_FIRST and not any(PATTERN_FLAG_RE.fullmatch(arg) for arg in args):
        return operands[1:]
    return operands


def _explores_source(command: str, payload: dict[str, Any]) -> bool:
    cwd = payload.get("cwd")
    if not isinstance(cwd, str) or not cwd.strip():
        return False
    root = _repo_root(cwd)
    if root is None:
        return False
    work_dir = Path(cwd)
    session_roots = _session_read_roots(payload)
    root_call = _is_root_call(payload)

    def blocked(path: str) -> bool:
        return _path_is_blocked(path, work_dir, root, session_roots)

    for tokens in _shell_lines(command):
        for words, piped in _segments(tokens):
            while words and (re.match(r"^\w+=", words[0]) or _command_name(words[0]) in WRAPPERS):
                words = words[1:]
            if not words:
                continue
            name = _command_name(words[0])
            args = [_unquote(word) for word in words[1:]]
            if name in CD_COMMANDS:
                target = next((arg for arg in args if not arg.startswith("-")), "")
                resolved = _resolve(target, work_dir) if target else None
                if resolved is not None:
                    work_dir = resolved
                continue
            if name == "git":
                index = 0
                extra: list[str] = []
                while index < len(args) and args[index].startswith("-"):
                    if args[index] in ("-C", "-c") and index + 1 < len(args):
                        if args[index] == "-C":
                            extra.append(args[index + 1])
                        index += 1
                    index += 1
                if index >= len(args) or args[index] not in GIT_SEARCH_SUBCOMMANDS:
                    continue
                name, args = "git-" + args[index], args[index + 1 :] + extra
                recursive = True
            elif root_call and name in ROOT_READERS:
                recursive = False
            elif name in ALWAYS_RECURSIVE | FLAG_RECURSIVE | NEVER_RECURSIVE:
                recursive = _is_recursive(name, args)
            else:
                continue
            paths = []
            for arg in _operands(name, args):
                path = GLOB_CHARS_RE.split(arg, 1)[0]
                if path:
                    paths.append(path)
            if any(blocked(path) for path in paths):
                return True
            if not recursive:
                # With no path, a listing or search runs in the working directory.
                if not paths and not piped and _inside_blocked_tree(work_dir, root):
                    return True
                continue
            existing = [
                resolved
                for path in paths
                if (resolved := _resolve(path, work_dir)) is not None and resolved.exists()
            ]
            if any(_sweeps_blocked_tree(path, root) for path in existing):
                return True
            if not existing and not (piped and name in STDIN_SEARCHERS):
                if _sweeps_blocked_tree(work_dir, root) or _inside_blocked_tree(work_dir, root):
                    return True
    return False


def _deny_unless_explorer(payload: dict[str, Any], reason: str) -> dict[str, Any]:
    if payload.get("agent_type") == EXPLORER_AGENT:
        return {}
    marker = _marker_path(payload)
    if marker is None or not marker.exists():
        return {}
    return _hook_output("PreToolUse", reason=reason)


SOURCE_SEARCH_REASON = (
    f"fable-opus-orchestrator: only haiku-xhigh may search or list {SOURCE_NAMES}, "
    "whether with Grep, Glob or a shell command (grep, rg, "
    "find, ls, git grep, Get-ChildItem, Select-String), including a recursive search that would "
    'sweep them. Dispatch a haiku-xhigh explorer (subagent_type "haiku-xhigh", model "haiku") for '
    "the lookup, then Read only the files it names or your brief lists "
    f"(see {SKILL_REFERENCE})."
)


def _runs_build_test_or_lint(command: str) -> bool:
    command = HEREDOC_RE.sub(r"\3", command)
    return BUILD_TEST_LINT_RE.search(QUOTED_RE.sub(" ", command)) is not None


def guard_bash(payload: dict[str, Any]) -> dict[str, Any]:
    if payload.get("tool_name") not in SHELL_TOOLS:
        return {}
    tool_input = payload.get("tool_input")
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    if not isinstance(command, str):
        return {}
    if not _runs_build_test_or_lint(command):
        if _explores_source(command, payload):
            return _deny_unless_explorer(payload, SOURCE_SEARCH_REASON)
        return {}
    return _guard(
        payload,
        reason=(
            "fable-opus-orchestrator is active for this session: the root thread must not "
            "run build, test, or lint commands itself. Delegate to a haiku-xhigh gate runner or Sonnet tester "
            f"subagent via the Agent tool (see {SKILL_REFERENCE})."
        ),
    )


def guard_agent(payload: dict[str, Any]) -> dict[str, Any]:
    """Deny an Agent call that would run on Haiku outside haiku-xhigh, or outside an effort tier.

    An explicit Haiku model is denied for every caller, armed or not, unless the type is
    haiku-xhigh, so a built-in type can never run on Haiku. The Agent
    call has no effort parameter: effort comes only from the agent definition's
    `effort` frontmatter, so the root must dispatch one of the tier types in
    .claude/agents/. The call's `model` overrides the definition's, so it must
    also match the tier, or `haiku-xhigh` with `model: opus` would run Opus at
    xhigh effort. The types in UNTIERED_AGENTS may omit both.
    """
    if payload.get("tool_name") != "Agent":
        return {}
    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return {}
    reason = (
        "fable-opus-orchestrator: dispatch an effort-tier agent type with its matching model: "
        'subagent_type "haiku-xhigh" (exploration, short traces, running gates) with model "haiku"; '
        '"sonnet-high" (implementation of a decided design up to about 10 files, fix rounds, '
        'unit tests, reproductions, one-task review) '
        'with model "sonnet"; "opus-medium" (big changes over about 10 files, prototype, '
        'debugging, calculations, security, final review) with model "opus". Haiku runs only as haiku-xhigh '
        f'(see {SKILL_REFERENCE}).'
    )
    model = tool_input.get("model")
    model = model.strip().casefold() if isinstance(model, str) else ""
    subagent_type = tool_input.get("subagent_type")
    if model == "haiku" and subagent_type != "haiku-xhigh":
        return _hook_output("PreToolUse", reason=reason)
    if subagent_type in UNTIERED_AGENTS:
        return {}
    if AGENT_TIERS.get(subagent_type) == model:
        return {}
    return _guard(payload, reason=reason)


def _guard(payload: dict[str, Any], *, reason: str | None = None) -> dict[str, Any]:
    marker = _marker_path(payload)
    if marker is None or not marker.exists() or not _is_root_call(payload):
        return {}
    return _hook_output(
        "PreToolUse",
        reason=reason
        or (
            "fable-opus-orchestrator is active for this session: the root thread must not "
            "edit application source itself. Delegate the change to a sonnet-high or "
            f"opus-medium worker subagent via the Agent tool (see {SKILL_REFERENCE})."
        ),
    )


def _agent_stops_path(payload: dict[str, Any]) -> Path | None:
    marker = _marker_path(payload)
    return None if marker is None else marker.with_name(AGENT_STOPS_NAME)


def _read_agent_stops(path: Path) -> dict[str, float]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {key: value for key, value in data.items() if isinstance(value, (int, float))}


def agent_stop(payload: dict[str, Any]) -> dict[str, Any]:
    """Record when a subagent last went idle, so guard_send can spot an expired cache."""
    agent_id = payload.get("agent_id")
    path = _agent_stops_path(payload)
    if not isinstance(agent_id, str) or not agent_id or path is None:
        return {}
    stops = _read_agent_stops(path)
    stops[agent_id] = time.time()
    try:
        path.write_text(json.dumps(stops), encoding="utf-8")
    except OSError:
        pass
    return {}


def guard_send(payload: dict[str, Any]) -> dict[str, Any]:
    """Deny continuing an agent idle longer than the prompt-cache lifetime.

    Its whole transcript would be re-read uncached, which costs more than a
    fresh agent with the findings pasted into its brief.
    """
    if payload.get("tool_name") != "SendMessage":
        return {}
    tool_input = payload.get("tool_input")
    target = tool_input.get("to") if isinstance(tool_input, dict) else None
    path = _agent_stops_path(payload)
    if not isinstance(target, str) or path is None:
        return {}
    stopped_at = _read_agent_stops(path).get(target)
    if stopped_at is None or time.time() - stopped_at <= AGENT_IDLE_LIMIT_SECONDS:
        return {}
    return _hook_output(
        "PreToolUse",
        reason=(
            f"fable-opus-orchestrator: agent {target} has been idle for more than "
            f"{AGENT_IDLE_LIMIT_SECONDS // 60} minutes, so its prompt cache has expired. Do not "
            "continue it; dispatch a fresh agent of the tier the task needs, with the earlier "
            f"findings and the new instruction pasted into its brief (see {SKILL_REFERENCE})."
        ),
    )


MODES = {
    "session-start": session_start,
    "agent-stop": agent_stop,
    "guard-send": guard_send,
    "skill-arm": skill_arm,
    "guard-edit": guard_edit,
    "guard-read": guard_read,
    "guard-bash": guard_bash,
    "guard-agent": guard_agent,
}


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    handler = MODES.get(mode)
    if handler is None:
        print(json.dumps(_hook_output("PreToolUse", reason="Unknown fable-opus-orchestrator hook mode.")))
        return 0
    try:
        payload = json.load(sys.stdin)
        if not isinstance(payload, dict):
            raise ValueError("Hook input must be a JSON object.")
        result = handler(payload)
    except Exception:
        result = {}
    print(json.dumps(result, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
