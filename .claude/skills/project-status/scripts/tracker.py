"""Local project status writer. Python standard library only."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import sys
import tempfile
import time

import usage


STATUSES = ('spec', 'plan', 'implementing', 'implemented', 'done', 'blocked', 'cancelled')
# Schema 2 had these three hard-coded; only an upgrade from it uses them.
VERSION_2_CHECKS = ['npm run typecheck', 'npm run lint', 'npm test']
KINDS = ('feature', 'bug', 'skill', 'chore')
ARTIFACT_KINDS = ('spec', 'plan', 'implementation', 'verification')
SUMMARY_FIELDS = {'id', 'title', 'kind', 'status', 'summary', 'owner', 'updatedAt'}


def now():
    return datetime.now(timezone.utc).isoformat(timespec='microseconds').replace('+00:00', 'Z')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def text(value):
    return isinstance(value, str) and bool(value.strip())


def checks_list(value):
    return isinstance(value, list) and all(text(command) for command in value) and len(set(value)) == len(value)


def safe_path(value):
    require(text(value) and '\\' not in value and ':' not in value and
            not PurePosixPath(value).is_absolute() and
            all(part not in ('..', '.') for part in value.split('/')) and
            all(value.split('/')), 'Artifact paths must be repository-relative POSIX paths')


def validate_task(item):
    require(isinstance(item, dict), 'Invalid task')
    identifier = item.get('id')
    require(isinstance(identifier, str) and re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', identifier), 'Invalid task ID')
    require(text(item.get('title')) and item.get('status') in STATUSES and item.get('kind') in KINDS, 'Invalid task metadata')
    for field in ('summary', 'owner', 'blockedReason', 'completionNote', 'createdAt', 'updatedAt'):
        require(isinstance(item.get(field), str), f'Invalid {field}')
    require(isinstance(item.get('artifacts'), list), 'Invalid artifacts')
    for artifact in item['artifacts']:
        require(isinstance(artifact, dict) and artifact.get('kind') in ARTIFACT_KINDS, 'Invalid artifact kind')
        safe_path(artifact.get('path'))
    require(isinstance(item.get('verification'), list), 'Invalid verification')
    for check in item['verification']:
        require(isinstance(check, dict) and text(check.get('command')) and
                check.get('result') in ('passed', 'failed', 'not-run') and
                text(check.get('summary')) and text(check.get('at')), 'Invalid verification evidence')
    require(isinstance(item.get('history'), list) and item['history'], 'History required')
    for event in item['history']:
        require(isinstance(event, dict) and event.get('to') in STATUSES and
                (event.get('from') is None or event.get('from') in STATUSES) and
                all(text(event.get(key)) for key in ('at', 'source', 'note')), 'Invalid history event')
    require(item['history'][-1]['to'] == item['status'], 'History/status mismatch')
    if item['status'] == 'blocked':
        require(text(item['blockedReason']), 'blocked requires blockedReason')
    if item['status'] == 'done':
        latest = {check['command']: check['result'] for check in item['verification']}
        required = item.get('requiredChecks')
        require(checks_list(required), 'done requires the requiredChecks it was verified against')
        missing = [command for command in required if latest.get(command) != 'passed']
        require(not missing, f'done requires these checks to pass: {", ".join(missing)}')
        require(latest and all(result == 'passed' for result in latest.values()) and text(item['completionNote']),
                'done requires at least one check, no failed check, and a completionNote')
    return item


def validate_index(data):
    require(isinstance(data, dict) and data.get('schemaVersion') == 3, 'Unsupported schemaVersion; run tracker.py init')
    require(set(data) == {'schemaVersion', 'project', 'revision', 'updatedAt', 'requiredChecks', 'items'},
            'Index contains invalid or detailed fields')
    require(text(data.get('project')) and text(data.get('updatedAt')), 'Invalid project metadata')
    require(type(data.get('revision')) is int and data['revision'] >= 0, 'Invalid revision')
    require(checks_list(data.get('requiredChecks')), 'requiredChecks must be an array of unique commands')
    require(isinstance(data.get('items'), list), 'items must be an array')
    ids = set()
    for item in data['items']:
        require(isinstance(item, dict) and set(item) == SUMMARY_FIELDS, 'Index item contains invalid or detailed fields')
        identifier = item.get('id')
        require(isinstance(identifier, str) and re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', identifier), 'Invalid item ID')
        require(identifier not in ids, 'Duplicate item ID')
        ids.add(identifier)
        require(text(item.get('title')) and item.get('status') in STATUSES and item.get('kind') in KINDS, 'Invalid item metadata')
        require(isinstance(item.get('summary'), str) and isinstance(item.get('owner'), str), 'Invalid summary fields')
        require(text(item.get('updatedAt')), 'Invalid item timestamp')
    return data


def validate_detail(data, identifier=None):
    require(isinstance(data, dict) and data.get('schemaVersion') == 1, 'Unsupported task detail schemaVersion')
    require(type(data.get('revision')) is int and data['revision'] >= 0, 'Invalid task revision')
    if identifier is not None:
        require(data.get('id') == identifier, f'Task detail ID does not match {identifier}')
    validate_task(data)
    return data


def location(root):
    return Path(root).resolve() / 'docs/project-status/status.json'


def tasks_location(root):
    return Path(root).resolve() / 'docs/project-status/tasks'


def summary(detail):
    return {key: detail[key] for key in ('id', 'title', 'kind', 'status', 'summary', 'owner', 'updatedAt')}


def read_json(file):
    return json.loads(file.read_text(encoding='utf-8-sig'))


def read_index(root):
    return validate_index(read_json(location(root)))


def read_details(root):
    folder = tasks_location(root)
    require(folder.is_dir(), 'Missing task details folder')
    details = {}
    for file in folder.glob('*.json'):
        detail = validate_detail(read_json(file), file.stem)
        require(file.stem not in details, 'Duplicate task detail')
        details[file.stem] = detail
    return details


def details_match(index, details):
    if set(item['id'] for item in index['items']) != set(details):
        return False
    indexed = {item['id']: item for item in index['items']}
    return (
        max((item['revision'] for item in details.values()), default=0) == index['revision'] and
        all(indexed[identifier] == summary(detail) for identifier, detail in details.items())
    )


def repairable_index(index, details):
    next_revision = index['revision'] + 1
    changed = [item for item in details.values() if item['revision'] == next_revision]
    if len(changed) != 1 or any(item['revision'] > next_revision for item in details.values()):
        return False
    previous = {item['id']: item for item in index['items']}
    changed_id = changed[0]['id']
    if any(identifier not in details for identifier in previous):
        return False
    if any(identifier not in previous and identifier != changed_id for identifier in details):
        return False
    return all(
        identifier == changed_id or previous[identifier] == summary(detail)
        for identifier, detail in details.items()
        if identifier in previous
    )


def make_index(project, revision, updated_at, details, checks):
    return validate_index(dict(schemaVersion=3, project=project, revision=revision,
                               updatedAt=updated_at, requiredChecks=checks,
                               items=[summary(item) for item in details.values()]))


def save(file, data, validator):
    validator(data)
    fd, temporary = tempfile.mkstemp(prefix='.status-', suffix='.tmp', dir=file.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.write('\n')
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, file)
    finally:
        Path(temporary).unlink(missing_ok=True)


def save_detail(root, detail):
    save(tasks_location(root) / f"{detail['id']}.json", detail, validate_detail)


def save_index(root, data):
    save(location(root), data, validate_index)


def upgrade_version_2(root, data, checks):
    """Record which checks finished items were verified against, then move the list into the index."""
    for file in tasks_location(root).glob('*.json'):
        detail = read_json(file)
        if detail.get('status') == 'done' and 'requiredChecks' not in detail:
            detail['requiredChecks'] = VERSION_2_CHECKS
            save_detail(root, detail)
    save_index(root, dict(data, schemaVersion=3, requiredChecks=VERSION_2_CHECKS if checks is None else checks))


@contextmanager
def locked(file, wait=5.0):
    """A lock over a minute old belongs to a crashed writer; every write takes well under a second."""
    lock = file.with_suffix('.lock')
    deadline = time.monotonic() + wait
    while True:
        try:
            handle = lock.open('x', encoding='utf-8')
            break
        except FileExistsError:
            try:
                if time.time() - lock.stat().st_mtime > 60:
                    lock.unlink(missing_ok=True)
                    continue
            except FileNotFoundError:
                continue
            require(time.monotonic() < deadline, 'status.json is locked by another writer; try again')
            time.sleep(0.05)
    try:
        with handle:
            handle.write(str(os.getpid()))
        yield
    finally:
        lock.unlink(missing_ok=True)


def load_store(root, recover=False):
    index = read_index(root)
    details = read_details(root)
    if details_match(index, details):
        return index, details
    if recover and repairable_index(index, details):
        updated = next(item for item in details.values() if item['revision'] == index['revision'] + 1)
        repaired = make_index(index['project'], updated['revision'], updated['updatedAt'], details,
                              index['requiredChecks'])
        save_index(root, repaired)
        return repaired, details
    raise ValueError('Index and task details differ; run tracker.py init to recover an interrupted update')


def initialize(root, project, checks=None):
    file = location(root)
    file.parent.mkdir(parents=True, exist_ok=True)
    with locked(file):
        if file.exists():
            data = read_json(file)
            if isinstance(data, dict) and data.get('schemaVersion') == 2:
                upgrade_version_2(root, data, checks)
            index, _ = load_store(root, recover=True)
            if checks is not None and checks != index['requiredChecks']:
                save_index(root, dict(index, requiredChecks=checks))
        else:
            tasks_location(root).mkdir(parents=True, exist_ok=True)
            save_index(root, dict(schemaVersion=3, project=project, revision=0, updatedAt=now(),
                                  requiredChecks=checks or [], items=[]))
        board = file.with_name('index.html')
        if not board.exists():
            shutil.copyfile(Path(__file__).resolve().parents[1] / 'assets/index.html', board)
    return read_index(root)


def apply_change(root, change, expected_revision):
    file = location(root)
    require(isinstance(change, dict), 'Change must be an object')
    allowed = {'id', 'title', 'kind', 'status', 'summary', 'owner', 'artifacts',
               'blockedReason', 'verification', 'completionNote', 'source', 'note'}
    require(not (change.keys() - allowed), 'Unknown change fields')
    require(all(text(change.get(key)) for key in ('id', 'source', 'note')), 'id, source and note required')
    with locked(file):
        data, details = load_store(root, recover=True)
        require(type(expected_revision) is int and data['revision'] == expected_revision,
                'Revision conflict: reread status.json and reapply the intended change')
        stamp = now()
        item = details.get(change['id'])
        previous = item['status'] if item else None
        if item is None:
            require(text(change.get('title')) and 'status' in change, 'New items require title and status')
            item = dict(schemaVersion=1, revision=0, id=change['id'], title=change['title'],
                        kind=change.get('kind', 'feature'), status=change['status'], summary='', owner='',
                        artifacts=[], verification=[], blockedReason='', completionNote='',
                        createdAt=stamp, updatedAt=stamp, history=[])
            details[change['id']] = item
        target = change.get('status', item['status'])
        if target in ('spec', 'plan', 'implementing') and (target != previous or 'status' in change):
            item['verification'] = []
            item['completionNote'] = ''
        for key in ('title', 'kind', 'status', 'summary', 'owner', 'blockedReason', 'completionNote'):
            if key in change:
                item[key] = change[key]
        if target != 'blocked':
            item['blockedReason'] = ''
        artifacts = change.get('artifacts', [])
        require(isinstance(artifacts, list), 'artifacts must be an array')
        for artifact in artifacts:
            require(isinstance(artifact, dict), 'Invalid artifact')
            safe_path(artifact.get('path'))
            resolved = (Path(root).resolve() / artifact['path']).resolve()
            require(resolved.is_relative_to(Path(root).resolve()) and resolved.is_file(),
                    'Artifact must exist inside repository')
            if artifact not in item['artifacts']:
                item['artifacts'].append(artifact)
        checks = change.get('verification', [])
        require(isinstance(checks, list) and all(isinstance(check, dict) for check in checks),
                'verification must be an array of objects')
        evidence = [dict(check, at=stamp) for check in checks]
        item['verification'].extend(evidence)
        # Finished items keep the list they met, so changing requiredChecks never invalidates them.
        if target != 'done':
            item.pop('requiredChecks', None)
        elif previous != 'done' or 'status' in change:
            item['requiredChecks'] = data['requiredChecks']
        item['revision'] = data['revision'] + 1
        item['updatedAt'] = stamp
        item['history'].append(dict(at=stamp, source=change['source'], note=change['note'],
                                    **{'from': previous, 'to': target},
                                    blockedReason=item['blockedReason'], verification=evidence,
                                    artifacts=artifacts))
        validate_detail(item, change['id'])
        save_detail(root, item)
        data['revision'] = item['revision']
        data['updatedAt'] = stamp
        data['items'] = [summary(details[entry['id']]) for entry in data['items']]
        if previous is None:
            data['items'].append(summary(item))
        save_index(root, data)
        return data


def record_usage(root, item):
    """The status is already saved, so a token-usage problem is reported and never fails the change."""
    try:
        usage.after_apply(root, item['id'], item['status'])
    except Exception as error:  # noqa: BLE001
        print(f'Token usage not updated: {error}', file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path.cwd(), help='Repository/worktree root')
    sub = parser.add_subparsers(dest='command', required=True)
    init = sub.add_parser('init', help='Create or upgrade tracking data and copy the board')
    init.add_argument('--project', required=True)
    init.add_argument('--check', action='append', metavar='COMMAND',
                      help='Command that must pass before done; repeat for each. Replaces the current list')
    sub.add_parser('validate', help='Validate index and all task details without modifying them')
    apply = sub.add_parser('apply', help='Apply one JSON change with revision protection')
    apply.add_argument('--change-file', required=True, help='JSON file, or - to read standard input')
    apply.add_argument('--expected-revision', type=int, required=True)
    args = parser.parse_args()
    try:
        if args.command == 'init':
            data = initialize(args.root, args.project, args.check)
        elif args.command == 'validate':
            data, _ = load_store(args.root)
        else:
            change = json.load(sys.stdin) if args.change_file == '-' else read_json(Path(args.change_file))
            data = apply_change(args.root, change, args.expected_revision)
            record_usage(args.root, next(item for item in data['items'] if item['id'] == change['id']))
        print(json.dumps(dict(revision=data['revision'], items=len(data['items']))))
    except (ValueError, OSError, TypeError, KeyError) as error:
        parser.exit(1, f'Tracking error: {error}\n')


if __name__ == '__main__':
    main()
