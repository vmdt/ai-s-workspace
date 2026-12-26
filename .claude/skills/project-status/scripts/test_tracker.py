import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
from unittest import mock
import unittest
import sys


sys.dont_write_bytecode = True


SCRIPT = Path(__file__).with_name('tracker.py')
sys.path.insert(0, str(SCRIPT.parent))
CHECKS = ['make lint', 'make test']


class TrackerTests(unittest.TestCase):
    def setUp(self):
        self.assertTrue(SCRIPT.exists(), 'Persistent tracking helper is not implemented')
        spec = importlib.util.spec_from_file_location('tracker', SCRIPT)
        self.tracker = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.tracker)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.file = self.root / 'docs/project-status/status.json'
        (self.root / 'spec.md').write_text('# Spec', encoding='utf-8')
        self.tracker.initialize(self.root, 'Example', CHECKS)

    def read(self):
        return json.loads(self.file.read_text(encoding='utf-8'))

    def read_detail(self, identifier='customer-search'):
        file = self.file.parent / 'tasks' / f'{identifier}.json'
        return json.loads(file.read_text(encoding='utf-8'))

    def apply(self, **fields):
        change = dict(id='customer-search', source='writing-plans', note='Plan saved')
        change.update(fields)
        return self.tracker.apply_change(self.root, change, self.read()['revision'])

    def test_initialize_preserves_existing_data_and_board(self):
        self.apply(title='Customer search', status='spec')
        before = self.file.read_bytes()
        self.tracker.initialize(self.root, 'Other name')
        self.assertEqual(before, self.file.read_bytes())
        self.assertTrue(self.file.with_name('index.html').exists())

    def test_resume_reuses_item_and_retains_history_and_artifacts(self):
        self.apply(title='Customer search', status='spec', artifacts=[{'kind': 'spec', 'path': 'spec.md'}])
        self.apply(status='implementing')
        self.apply(summary='Resume after interruption')
        data = self.read()
        self.assertEqual(len(data['items']), 1)
        item = self.read_detail()
        self.assertEqual(item['status'], 'implementing')
        self.assertEqual(len(item['history']), 3)
        self.assertEqual(item['artifacts'][0]['path'], 'spec.md')

    def test_invalid_updates_never_change_file(self):
        self.apply(title='Customer search', status='spec')
        for fields in [dict(status='unknown'), dict(status='blocked'), dict(status='done'),
                       dict(artifacts=[{'kind': 'spec', 'path': '../outside.md'}]),
                       dict(artifacts=[{'kind': 'spec', 'path': 'missing.md'}]),
                       dict(unknown='typo')]:
            with self.subTest(fields=fields):
                before = (self.file.read_bytes(), self.read_detail().copy())
                with self.assertRaises(ValueError):
                    self.apply(**fields)
                self.assertEqual(before[0], self.file.read_bytes())
                self.assertEqual(before[1], self.read_detail())

    def test_change_can_come_from_standard_input(self):
        def run(text):
            return subprocess.run([sys.executable, '-B', str(SCRIPT), '--root', str(self.root), 'apply',
                                   '--change-file', '-', '--expected-revision', '0'],
                                  input=text, capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(1, run('{broken').returncode)
        self.assertEqual(0, self.read()['revision'])
        change = dict(id='customer-search', title='Tìm khách', status='spec', source='t', note='n')
        result = run(json.dumps(change, ensure_ascii=False))
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertEqual('Tìm khách', self.read_detail()['title'])

    def test_revision_conflict_and_lock_preserve_file(self):
        self.apply(title='Customer search', status='plan')
        before = self.file.read_bytes()
        with self.assertRaises(ValueError):
            self.tracker.apply_change(self.root, dict(id='customer-search', source='test', note='Stale'), 0)
        lock = self.file.with_suffix('.lock')
        lock.touch()
        with mock.patch.object(self.tracker.time, 'monotonic', side_effect=[0, 10]), self.assertRaises(ValueError):
            self.apply(summary='Concurrent edit')
        self.assertEqual(before, self.file.read_bytes())
        self.assertTrue(lock.exists())

    def test_done_requires_latest_passes_and_rework_clears_evidence(self):
        self.apply(title='Customer search', status='implementing')
        checks = [{'command': command, 'result': 'passed', 'summary': 'Exit 0'}
                  for command in CHECKS]
        self.apply(status='implemented', verification=checks)
        self.apply(status='done', completionNote='Acceptance criteria checked')
        self.assertEqual(self.read()['items'][0]['status'], 'done')
        self.apply(status='spec', note='Requirements changed')
        item = self.read_detail()
        self.assertEqual(item['verification'], [])
        self.assertEqual(item['completionNote'], '')
        with self.assertRaises(ValueError):
            self.apply(status='done', completionNote='Old tests passed')
        self.apply(status='implemented', verification=checks)
        self.apply(verification=[dict(command='make test', result='failed', summary='One assertion failed')])
        with self.assertRaises(ValueError):
            self.apply(status='done', completionNote='Ignore failure')

    def test_feature_done_needs_only_repository_checks(self):
        self.apply(title='Customer search', status='implementing')
        checks = [{'command': command, 'result': 'passed', 'summary': 'Exit 0'}
                  for command in CHECKS]
        self.apply(status='implemented', verification=checks)
        self.apply(status='done', completionNote='Acceptance criteria checked')
        self.assertEqual(self.read()['items'][0]['status'], 'done')

    def test_block_and_resume_keep_reason_in_history(self):
        self.apply(title='Customer search', status='implementing')
        self.apply(status='blocked', blockedReason='Missing API contract')
        self.apply(status='implementing', note='Contract supplied')
        item = self.read_detail()
        self.assertEqual(item['blockedReason'], '')
        self.assertEqual(item['history'][1]['blockedReason'], 'Missing API contract')

    def test_corrupt_file_is_not_overwritten(self):
        self.file.write_text('{invalid', encoding='utf-8')
        with self.assertRaises(ValueError):
            self.tracker.initialize(self.root, 'Example')
        self.assertEqual(self.file.read_text(encoding='utf-8'), '{invalid')

    def finish(self, checks):
        self.apply(title='Customer search', status='implementing')
        self.apply(status='done', completionNote='Checked', verification=[
            {'command': command, 'result': 'passed', 'summary': 'Exit 0'} for command in checks])

    def test_changing_required_checks_keeps_finished_items_valid(self):
        self.finish(CHECKS)
        self.tracker.initialize(self.root, 'Example', ['cargo test'])
        self.tracker.load_store(self.root)
        self.assertEqual(self.read()['requiredChecks'], ['cargo test'])
        self.assertEqual(self.read_detail()['requiredChecks'], CHECKS)
        self.apply(status='implementing')
        with self.assertRaisesRegex(ValueError, 'cargo test'):
            self.finish(CHECKS)

    def test_done_without_required_checks_still_needs_evidence(self):
        self.tracker.initialize(self.root, 'Example', [])
        with self.assertRaises(ValueError):
            self.finish([])

    def test_init_upgrades_version_2(self):
        npm = self.tracker.VERSION_2_CHECKS
        self.tracker.initialize(self.root, 'Example', npm)
        self.finish(npm)
        index, detail = self.read(), self.read_detail()
        del index['requiredChecks'], detail['requiredChecks']
        index['schemaVersion'] = 2
        self.file.write_text(json.dumps(index), encoding='utf-8')
        (self.file.parent / 'tasks/customer-search.json').write_text(json.dumps(detail), encoding='utf-8')
        self.tracker.initialize(self.root, 'Example')
        self.tracker.load_store(self.root)
        self.assertEqual((self.read()['schemaVersion'], self.read()['requiredChecks']), (3, npm))
        self.assertEqual(self.read()['revision'], index['revision'])


if __name__ == '__main__':
    unittest.main()
