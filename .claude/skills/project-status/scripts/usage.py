"""Token usage per tracked task and per agent run, read from Claude Code transcripts.

Python 3.9+ standard library only. Transcripts are an internal Claude Code format: when it changes,
read_transcript() and agent_files() are the only functions that need to follow it.
"""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time


SLUG = r'[a-z0-9]+(?:-[a-z0-9]+)*'
STEP = r'[A-Za-z0-9][\w.-]*'
MARKER = re.compile(rf'^[ \t>*_`-]*Tracking ID[*_`]*[ \t]*:[ \t*_`]*({SLUG})(?:#({STEP}))?(?![\w<])', re.I | re.M)
FIELDS = {'input': 'input_tokens', 'cacheWrite': 'cache_creation_input_tokens',
          'cacheRead': 'cache_read_input_tokens', 'output': 'output_tokens'}


def folder(root):
    return Path(root).resolve() / 'docs/project-status'


def read_json(file):
    return json.loads(file.read_text(encoding='utf-8-sig'))


def write_json(file, data):
    """Atomic write that leaves the file alone when nothing changed, so hooks do not dirty git."""
    content = json.dumps(data, ensure_ascii=False, indent=2) + '\n'
    if file.exists() and file.read_text(encoding='utf-8') == content:
        return
    file.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='.usage-', suffix='.tmp', dir=file.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as handle:
            handle.write(content)
        os.replace(temporary, file)
    finally:
        Path(temporary).unlink(missing_ok=True)


@contextmanager
def locked(root, wait=5.0):
    """Parallel subagents stop at the same time, so wait briefly; a lock over a minute old is a crash."""
    lock = local(root) / 'usage.lock'
    deadline = time.monotonic() + wait
    while True:
        try:
            lock.open('x').close()
            break
        except FileExistsError:
            try:
                if time.time() - lock.stat().st_mtime > 60:
                    lock.unlink(missing_ok=True)
                    continue
            except FileNotFoundError:
                continue
            if time.monotonic() > deadline:
                raise ValueError('Usage ledger is locked by another sync; try again')
            time.sleep(0.05)
    try:
        yield
    finally:
        lock.unlink(missing_ok=True)


def local(root):
    """Machine-local state. It ignores itself, so the project needs no .gitignore entry."""
    path = folder(root) / '.local'
    if not path.exists():
        path.mkdir(parents=True)
        (path / '.gitignore').write_text('*\n', encoding='utf-8')
    return path


# --- attribution log -------------------------------------------------------------------------

def events(root):
    file = folder(root) / '.local/attribution.jsonl'
    if not file.exists():
        return []
    return [json.loads(line) for line in file.read_text(encoding='utf-8').splitlines() if line.strip()]


def record(root, event):
    with (local(root) / 'attribution.jsonl').open('a', encoding='utf-8') as handle:
        handle.write(json.dumps(event) + '\n')


def parse_target(value):
    match = re.fullmatch(rf'({SLUG})(?:#({STEP}))?', value or '')
    if not match:
        raise ValueError(f'Invalid task "{value}"; use <tracking-id> or <tracking-id>#<step>')
    return match.group(1), match.group(2) or ''


def focus_at(log, session, moment):
    task = None
    for event in log:
        if event['type'] == 'focus' and event['session'] == session:
            if event['at'] <= moment or (task is None and event.get('fromStart')):
                task = event['task']
    return task


def known_tasks(root, log):
    index = folder(root) / 'status.json'
    items = read_json(index)['items'] if index.exists() else []
    return {item['id'] for item in items} | {event['task'] for event in log if event.get('task')}


# --- transcripts -----------------------------------------------------------------------------

def find_transcript(session):
    base = Path(os.environ.get('CLAUDE_CONFIG_DIR') or Path.home() / '.claude')
    if not re.fullmatch(r'[\w-]+', session or ''):
        return None
    return next(iter(sorted((base / 'projects').glob(f'*/{session}.jsonl'))), None)


def message_text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return '\n'.join(block.get('text') or '' for block in content if isinstance(block, dict))
    return ''


def read_transcript(file, main=False):
    """Return usage per API response, the agents this transcript dispatched, and its first prompt.

    One response is stored as several lines that repeat the same message id and usage, so counting
    lines inflates the total several times over. Key by id and keep the largest value seen.
    """
    messages, dispatched, prompt = {}, {}, None
    with file.open(encoding='utf-8', errors='replace') as handle:
        for line in handle:
            try:
                entry = json.loads(line)
            except ValueError:
                continue  # the last line may still be being written
            if not isinstance(entry, dict) or (main and entry.get('isSidechain')):
                continue
            message = entry.get('message')
            if not isinstance(message, dict):
                continue
            content = message.get('content')
            if entry.get('type') == 'user' and prompt is None:
                prompt = message_text(content)
            if entry.get('type') != 'assistant':
                continue
            for block in content if isinstance(content, list) else []:
                if isinstance(block, dict) and block.get('type') == 'tool_use' and block.get('name') in ('Agent', 'Task'):
                    dispatched[block.get('id')] = block.get('input') or {}
            usage, identifier = message.get('usage'), message.get('id')
            if not isinstance(usage, dict) or not identifier:
                continue
            seen = messages.setdefault(identifier, dict(model=message.get('model') or 'unknown',
                                                        at=entry.get('timestamp') or '', **dict.fromkeys(FIELDS, 0)))
            seen['endedAt'] = entry.get('timestamp') or seen['at']
            for name, source in FIELDS.items():
                seen[name] = max(seen[name], usage.get(source) or 0)
    return dict(messages=messages, dispatched=dispatched, prompt=prompt or '')


def agent_files(transcript):
    for file in sorted((transcript.with_suffix('') / 'subagents').glob('**/agent-*.jsonl')):
        meta_file = file.with_suffix('.meta.json')
        try:
            meta = read_json(meta_file)
        except (OSError, ValueError):
            meta = {}
        yield file.stem[len('agent-'):], file, meta if isinstance(meta, dict) else {}


def make_run(session, agent, messages, **fields):
    models = {}
    for message in messages:
        model = models.setdefault(message['model'], dict(requests=0, **dict.fromkeys(FIELDS, 0)))
        model['requests'] += 1
        for name in FIELDS:
            model[name] += message[name]
    return dict(session=session, agent=agent, **fields,
                startedAt=min(message['at'] for message in messages),
                endedAt=max(message['endedAt'] for message in messages),
                models=dict(sorted(models.items())))


def scan(session, transcript, log, known, previous):
    """Attribute one session. Returns [(task or None, run)]; previous maps agent -> (task, step)."""
    main = read_transcript(transcript, main=True)
    agents = {}
    for agent, file, meta in agent_files(transcript):
        agents[agent] = dict(read_transcript(file), meta=meta)

    # A fork's transcript can repeat its parent's responses; count every response once per session.
    counted = set(main['messages'])
    for data in sorted(agents.values(), key=lambda item: min((m['at'] for m in item['messages'].values()), default='')):
        data['own'] = [m for identifier, m in data['messages'].items() if identifier not in counted]
        counted |= set(data['messages'])

    owner = {call: 'main' for call in main['dispatched']}
    for agent, data in agents.items():
        for call in data['dispatched']:
            owner.setdefault(call, agent)
    assigned = {event['agent']: event for event in log if event['type'] == 'assign' and event['session'] == session}
    resolved = {}

    def resolve(agent, trail=()):
        """Explicit assignment, then the marker in the dispatch prompt, then the parent, then focus."""
        if agent in resolved:
            return resolved[agent]
        data, call = agents[agent], agents[agent]['meta'].get('toolUseId')
        parent = owner.get(call)
        source = main if parent == 'main' else agents.get(parent)
        request = source['dispatched'][call] if source else {}
        marker = MARKER.search(request.get('prompt') or data['prompt'])
        unknown = ''
        result = None
        if agent in assigned:
            result = (assigned[agent]['task'], assigned[agent].get('step', ''), 'assigned')
        elif marker and marker.group(1) in known:
            result = (marker.group(1), marker.group(2) or '', 'marker')
        elif marker:
            unknown = marker.group(1)
        if result is None and not unknown and parent in agents and parent not in trail:
            inherited = resolve(parent, trail + (agent,))
            if inherited[0]:
                result = (inherited[0], inherited[1], 'parent')
        if result is None and not unknown:
            task = focus_at(log, session, min((m['at'] for m in data['messages'].values()), default=''))
            if task:
                result = (task, '', 'focus')
        if result is None and agent in previous:
            result = (*previous[agent], 'previous')
        data['unknown'], data['request'] = unknown, request
        resolved[agent] = result or (None, '', 'none')
        return resolved[agent]

    found = []
    windows = {}
    for message in main['messages'].values():
        if any(message[name] for name in FIELDS):
            windows.setdefault(focus_at(log, session, message['at']), []).append(message)
    for task, messages in windows.items():
        found.append((task, make_run(session, 'main', messages, agentType='main', step='', label='', source='focus')))
    for agent, data in agents.items():
        messages = [message for message in data['own'] if any(message[name] for name in FIELDS)]
        if not messages:
            continue
        task, step, source = resolve(agent)
        meta, request = data['meta'], data['request']
        run = make_run(session, agent, messages, step=step, source=source,
                       agentType=meta.get('agentType') or request.get('subagent_type') or 'unknown',
                       label=meta.get('description') or request.get('description') or '')
        if data['unknown'] and task is None:
            run['unknownTask'] = data['unknown']
        found.append((task, run))
    return found


# --- ledger ----------------------------------------------------------------------------------

def read_ledgers(root):
    return {file.stem: read_json(file)['runs'] for file in sorted((folder(root) / 'usage').glob('*.json'))}


def total(models):
    result = dict(requests=0, **dict.fromkeys(FIELDS, 0))
    for model in models:
        for name in result:
            result[name] += model[name]
    return result


def summarize(runs):
    return dict(agents=len({(run['session'], run['agent']) for run in runs if run['agent'] != 'main'}),
                **total(model for run in runs for model in run['models'].values()))


def rollup(root, ledgers=None):
    ledgers = read_ledgers(root) if ledgers is None else ledgers
    write_json(folder(root) / 'usage.json',
               dict(schemaVersion=1, tasks={task: summarize(runs) for task, runs in sorted(ledgers.items())}))


def sync(root, sessions=(), transcripts=None):
    """Recompute whole sessions rather than adding increments, so running it twice changes nothing.

    Runs whose transcript is gone (another machine, or Claude Code's 30-day cleanup) are kept.
    """
    transcripts = transcripts or {}
    if not (folder(root) / 'status.json').exists():
        raise ValueError('No docs/project-status/status.json here; run tracker.py init first')
    unassigned = []
    with locked(root):
        log = events(root)
        ledgers = read_ledgers(root)
        before = set(ledgers)
        wanted = set(sessions) | {event['session'] for event in log}
        known = known_tasks(root, log) | before
        for session in sorted(wanted):
            transcript = transcripts.get(session) or find_transcript(session)
            if transcript is None or not Path(transcript).exists():
                continue
            previous = {run['agent']: (task, run['step']) for task, runs in ledgers.items()
                        for run in runs if run['session'] == session and run['agent'] != 'main'}
            found = scan(session, Path(transcript), log, known, previous)
            rescanned = {run['agent'] for _, run in found}
            if not any(event['type'] == 'focus' and event['session'] == session for event in log):
                rescanned.discard('main')  # the local log is lost: keep what the ledger already knows
            for task in ledgers:
                ledgers[task] = [run for run in ledgers[task]
                                 if run['session'] != session or run['agent'] not in rescanned]
            for task, run in found:
                if task is None:
                    unassigned.append(run)
                else:
                    ledgers.setdefault(task, []).append(run)
        for task, runs in list(ledgers.items()):
            file = folder(root) / 'usage' / f'{task}.json'
            if runs:
                runs.sort(key=lambda run: (run['startedAt'], run['session'], run['agent']))
                write_json(file, dict(schemaVersion=1, id=task, runs=runs))
            else:
                del ledgers[task]
                file.unlink(missing_ok=True)
        if ledgers or before:
            rollup(root, ledgers)
    return ledgers, unassigned


# --- commands --------------------------------------------------------------------------------

def current_session(value=None):
    session = value or os.environ.get('CLAUDE_CODE_SESSION_ID')
    if not session:
        raise ValueError('No session: run inside Claude Code or pass --session <id>')
    return session


def now():
    return datetime.now(timezone.utc).isoformat(timespec='milliseconds').replace('+00:00', 'Z')


def set_focus(root, session, task, from_start=False):
    record(root, dict(type='focus', session=session, task=task, at=now(), fromStart=from_start))


def after_apply(root, task, status):
    """Called by tracker.py after a status change. Closing a task also ends its focus."""
    session = os.environ.get('CLAUDE_CODE_SESSION_ID')
    if session and status in ('done', 'cancelled') and focus_at(events(root), session, now()) == task:
        set_focus(root, session, None)
    if session or events(root):
        sync(root, [session] if session else [])


def compact(value):
    for limit, suffix in ((1_000_000, 'M'), (1_000, 'K')):
        if value >= limit:
            return f'{value / limit:.1f}{suffix}'
    return str(value)


def columns(usage):
    fresh = usage['input'] + usage['cacheWrite']
    return [str(usage['requests'])] + [compact(value) for value in
                                       (fresh, usage['cacheRead'], usage['output'],
                                        fresh + usage['cacheRead'] + usage['output'])]


def table(headers, rows):
    widths = [max(len(row[i]) for row in [headers, *rows]) for i in range(len(headers))]
    lines = ['  '.join(cell.ljust(widths[i]) for i, cell in enumerate(row)).rstrip() for row in [headers, *rows]]
    return '\n'.join([lines[0], '  '.join('-' * width for width in widths), *lines[1:]])


NUMBERS = ['Requests', 'New input', 'Cache read', 'Output', 'Total']


def run_rows(runs):
    return [[run['agentType'], run['agent'][:12], run['step'] or '-', run['label'][:40] or '-',
             ', '.join(run['models']), *columns(total(run['models'].values()))] for run in runs]


RUN_HEADERS = ['Agent', 'Run', 'Step', 'Label', 'Model', *NUMBERS]


def grouped(runs, key):
    groups = {}
    for run in runs:
        for model, usage in run['models'].items():
            groups.setdefault(model if key == 'model' else run[key] or '-', []).append(usage)
    return [[name, *columns(total(items))] for name, items in sorted(groups.items())]


def report(root, task=None):
    ledgers = read_ledgers(root)
    if task is None:
        rows = [[name, str(summarize(runs)['agents']), *columns(summarize(runs))] for name, runs in ledgers.items()]
        return table(['Task', 'Agents', *NUMBERS], rows) if rows else 'No token usage recorded yet.'
    if task not in ledgers:
        return f'No token usage recorded for {task}.'
    runs = ledgers[task]
    parts = [f'{task}: total {columns(summarize(runs))[-1]} tokens, {summarize(runs)["agents"]} agent runs',
             table(RUN_HEADERS, run_rows(runs)),
             table(['By model', *NUMBERS], grouped(runs, 'model')),
             table(['By agent type', *NUMBERS], grouped(runs, 'agentType'))]
    if any(run['step'] for run in runs):
        parts.append(table(['By step', *NUMBERS], grouped(runs, 'step')))
    return '\n\n'.join(parts)


def hook():
    """Stop / SubagentStop / SessionEnd entry point. Tracking must never interrupt the work."""
    try:
        payload = json.load(sys.stdin)
        root = os.environ.get('CLAUDE_PROJECT_DIR') or payload['cwd']
        if (folder(root) / 'status.json').exists():
            session = payload['session_id']
            sync(root, [session], {session: payload['transcript_path']})
    except Exception as error:  # noqa: BLE001 - a hook that fails must not stop the agent
        print(f'Token tracking skipped: {error}', file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--root', type=Path, default=Path.cwd(), help='Repository/worktree root')
    sub = parser.add_subparsers(dest='command', required=True)
    focus = sub.add_parser('focus', help='Attribute this session to a task from now on')
    focus.add_argument('task', nargs='?')
    focus.add_argument('--clear', action='store_true', help='Stop attributing this session')
    focus.add_argument('--from-start', action='store_true', help='Also count the session so far, if it had no focus yet')
    focus.add_argument('--session')
    assign = sub.add_parser('assign', help='Correct the task of one agent run')
    assign.add_argument('agent')
    assign.add_argument('task', help='<tracking-id> or <tracking-id>#<step>')
    assign.add_argument('--session')
    syncing = sub.add_parser('sync', help='Recompute usage from the transcripts on this machine')
    syncing.add_argument('--session', action='append', default=[])
    sub.add_parser('status', help='Show the current focus and unattributed runs')
    reporting = sub.add_parser('report', help='Show usage for all tasks, or per agent run for one task')
    reporting.add_argument('task', nargs='?')
    reporting.add_argument('--json', action='store_true')
    sub.add_parser('rollup', help='Rebuild usage.json from the ledgers, for example after a merge')
    sub.add_parser('hook', help='Claude Code hook entry point; reads the event from stdin')
    args = parser.parse_args()
    if args.command == 'hook':
        return hook()
    try:
        if args.command == 'focus':
            session = current_session(args.session)
            if args.clear == bool(args.task):
                raise ValueError('Pass a tracking ID or --clear')
            if args.task and '#' in args.task:
                raise ValueError('Focus takes a tracking ID; put steps in the dispatch prompt')
            task = parse_target(args.task)[0] if args.task else None
            if task and task not in known_tasks(args.root, []):
                print(f'Note: {task} is not in status.json yet; create it with tracker.py apply', file=sys.stderr)
            set_focus(args.root, session, task, args.from_start)
            print(json.dumps(dict(session=session, focus=task)))
        elif args.command == 'assign':
            session = current_session(args.session)
            task, step = parse_target(args.task)
            if task not in known_tasks(args.root, events(args.root)):
                raise ValueError(f'Unknown task {task}')
            record(args.root, dict(type='assign', session=session, agent=args.agent, task=task, step=step))
            sync(args.root, [session])
            print(json.dumps(dict(agent=args.agent, task=task, step=step)))
        elif args.command in ('sync', 'status'):
            sessions = list(getattr(args, 'session', []))
            if os.environ.get('CLAUDE_CODE_SESSION_ID'):
                sessions.append(os.environ['CLAUDE_CODE_SESSION_ID'])
            ledgers, unassigned = sync(args.root, sessions)
            if args.command == 'status' and sessions:
                print(f'Focus: {focus_at(events(args.root), sessions[-1], now()) or "none"}')
            print(f'Tasks with usage: {len(ledgers)}')
            if unassigned:
                print('\nNot attributed to a task:\n' + table(RUN_HEADERS, run_rows(unassigned)))
                for run in unassigned:
                    if run.get('unknownTask'):
                        print(f'{run["agent"]}: unknown tracking ID "{run["unknownTask"]}" in its prompt')
        elif args.command == 'report':
            if args.json:
                ledgers = read_ledgers(args.root)
                print(json.dumps(ledgers if args.task is None else ledgers.get(args.task, []), ensure_ascii=False, indent=2))
            else:
                print(report(args.root, args.task))
        else:
            rollup(args.root)
    except (ValueError, OSError, TypeError, KeyError) as error:
        parser.exit(1, f'Usage error: {error}\n')


if __name__ == '__main__':
    main()
