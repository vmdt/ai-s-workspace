import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).parent))
import usage  # noqa: E402

SESSION = 'session-1'


def reply(identifier, minute, output=10, tools=(), lines=1, **tokens):
    counts = dict(input_tokens=1, cache_creation_input_tokens=2, cache_read_input_tokens=3, output_tokens=output)
    counts.update(tokens)
    content = [{'type': 'tool_use', 'id': call, 'name': 'Agent', 'input': data} for call, data in tools]
    entry = dict(type='assistant', timestamp=f'2026-01-01T10:{minute:02d}:00.000Z',
                 message=dict(id=identifier, model='model-a', content=content, usage=counts))
    return [entry] * lines


class UsageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / 'repo'
        self.transcript = Path(temp.name) / 'home' / f'{SESSION}.jsonl'
        self.board = self.root / 'docs/project-status'
        self.board.mkdir(parents=True)
        (self.board / 'status.json').write_text(json.dumps(dict(items=[{'id': 'search'}, {'id': 'export'}])))

    def main(self, *replies):
        self.write(self.transcript, [entry for lines in replies for entry in lines])

    def agent(self, name, *replies, call=None, prompt='Do it', kind='sonnet-high'):
        file = self.transcript.with_suffix('') / 'subagents' / f'agent-{name}.jsonl'
        self.write(file, [dict(type='user', message=dict(content=prompt))] + [e for lines in replies for e in lines])
        file.with_suffix('.meta.json').write_text(json.dumps(dict(agentType=kind, toolUseId=call, description='Label')))

    @staticmethod
    def write(file, entries):
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text('\n'.join(json.dumps(entry) for entry in entries))

    def focus(self, minute, task, **extra):
        usage.record(self.root, dict(type='focus', session=SESSION, task=task,
                                     at=f'2026-01-01T10:{minute:02d}:30.000Z', **extra))

    def sync(self):
        return usage.sync(self.root, [SESSION], {SESSION: self.transcript})

    def runs(self, task):
        return {run['agent']: run for run in usage.read_ledgers(self.root).get(task, [])}

    def output(self, task, agent='main'):
        return self.runs(task)[agent]['models']['model-a']['output']

    def test_repeated_lines_of_one_response_count_once(self):
        self.focus(0, 'search')
        self.main(reply('m1', 1, lines=4), reply('m2', 2))
        self.sync()
        self.assertEqual(self.runs('search')['main']['models']['model-a'],
                         dict(requests=2, input=2, cacheWrite=4, cacheRead=6, output=20))

    def test_agents_follow_their_marker_even_when_focus_differs(self):
        self.focus(0, 'search')
        self.main(reply('m1', 1, tools=[('c1', dict(prompt='**Tracking ID:** export#task-2\nBuild it')), ('c2', dict(prompt='x'))]))
        self.agent('a1', reply('s1', 2), call='c1')
        self.agent('a2', reply('s2', 2), call='c2')
        self.sync()
        self.assertEqual((self.runs('export')['a1']['step'], self.runs('export')['a1']['source']), ('task-2', 'marker'))
        self.assertEqual(self.runs('search')['a2']['source'], 'focus')
        self.assertEqual(json.loads((self.board / 'usage.json').read_text())['tasks']['export']['agents'], 1)

    def test_nested_agent_inherits_and_fork_history_is_not_counted_twice(self):
        self.main(reply('m1', 1, tools=[('c1', dict(prompt='Tracking ID: export'))]))
        self.agent('a1', reply('s1', 2, tools=[('c2', dict(prompt='look up'))]), call='c1')
        self.agent('a2', reply('m1', 1), reply('s2', 3, output=7), call='c2', kind='fork')
        self.sync()
        self.assertEqual(self.output('export', 'a2'), 7)
        self.assertEqual(self.runs('export')['a2']['source'], 'parent')

    def test_main_session_is_split_by_focus(self):
        self.main(reply('m1', 1, output=5), reply('m2', 3, output=6), reply('m3', 5, output=7), reply('m4', 7, output=8))
        self.focus(2, 'search', fromStart=True)
        self.focus(4, 'export')
        self.focus(6, None)
        _, unassigned = self.sync()
        self.assertEqual((self.output('search'), self.output('export')), (11, 7))
        self.assertEqual([run['models']['model-a']['output'] for run in unassigned], [8])

    def test_unknown_marker_is_reported_not_guessed_and_can_be_assigned(self):
        self.focus(0, 'search')
        self.main(reply('m1', 1, tools=[('c1', dict(prompt='Tracking ID: serach'))]))
        self.agent('a1', reply('s1', 2), call='c1')
        _, unassigned = self.sync()
        self.assertEqual([run['unknownTask'] for run in unassigned], ['serach'])
        usage.record(self.root, dict(type='assign', session=SESSION, agent='a1', task='search', step='s'))
        self.sync()
        self.assertEqual(self.runs('search')['a1']['source'], 'assigned')

    def test_sync_is_idempotent_and_grows_with_a_resumed_agent(self):
        self.main(reply('m1', 1, tools=[('c1', dict(prompt='Tracking ID: export'))]))
        self.agent('a1', reply('s1', 2), call='c1')
        self.sync()
        ledger = self.board / 'usage/export.json'
        first, stamp = ledger.read_bytes(), ledger.stat().st_mtime_ns
        self.sync()
        self.assertEqual((ledger.read_bytes(), ledger.stat().st_mtime_ns), (first, stamp))
        self.agent('a1', reply('s1', 2), reply('s3', 9), call='c1')
        self.sync()
        self.assertEqual(self.output('export', 'a1'), 20)

    def test_deleted_transcripts_and_lost_local_log_keep_recorded_usage(self):
        self.focus(0, 'search')
        self.main(reply('m1', 1, tools=[('c1', dict(prompt='x'))]))
        self.agent('a1', reply('s1', 2), call='c1')
        self.sync()
        before = self.runs('search')
        (self.board / '.local/attribution.jsonl').unlink()
        self.sync()
        self.assertEqual(set(self.runs('search')), set(before))
        self.assertEqual(self.output('search'), 10)
        self.transcript.unlink()
        self.sync()
        self.assertEqual(set(self.runs('search')), set(before))

    def test_hook_never_fails_and_ignores_untracked_projects(self):
        script = Path(usage.__file__)
        env = dict(os.environ, CLAUDE_PROJECT_DIR=str(self.root))
        for stdin in ('not json', '{}', json.dumps(dict(session_id=SESSION, transcript_path='/missing', cwd='/'))):
            with self.subTest(stdin=stdin):
                done = subprocess.run([sys.executable, script, 'hook'], input=stdin, env=env, text=True, capture_output=True)
                self.assertEqual((done.returncode, done.stdout), (0, ''))
        (self.board / 'status.json').unlink()
        before = set(self.board.iterdir())
        subprocess.run([sys.executable, script, 'hook'], input='{}', env=env, text=True, capture_output=True)
        self.assertEqual(set(self.board.iterdir()), before)

    def test_marker_format(self):
        for prompt, expected in {'Tracking ID: search': ('search', None), '- **Tracking ID:** `search#t.1`': ('search', 't.1'),
                                 '> **Tracking ID**: search': ('search', None), 'Tracking ID: <id>': None,
                                 'Tracking ID: [existing]': None, 'the Tracking ID: search': None}.items():
            with self.subTest(prompt=prompt):
                match = usage.MARKER.search(f'Intro\n{prompt}\nrest')
                self.assertEqual(match and match.groups(), expected)


if __name__ == '__main__':
    unittest.main()
