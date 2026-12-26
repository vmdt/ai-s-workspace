"""Tests for the fable-opus-orchestrator PreToolUse and SessionStart hooks."""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import hook


class HookTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        (self.root / 'fe' / 'src').mkdir(parents=True)
        (self.root / 'fe-old').mkdir()
        (self.root / 'fex').mkdir()
        (self.root / 'be' / 'app' / 'services').mkdir(parents=True)
        (self.root / 'be' / 'tests' / 'unit').mkdir(parents=True)
        (self.root / 'be-old').mkdir()
        (self.root / 'docs' / 'plans').mkdir(parents=True)
        (self.root / 'docs' / 'specs').mkdir(parents=True)
        (self.root / '.claude' / 'skills' / 'fable-opus-orchestrator').mkdir(parents=True)
        (self.root / '.agents' / 'skills' / 'x').mkdir(parents=True)

        # The session's scratchpad and its parent, kept OUTSIDE the fake repo tree --
        # this mirrors the real scratchpad_dir, which sits under the system temp
        # directory and is never nested inside the repository being worked on.
        self.session_temp = tempfile.TemporaryDirectory()
        self.session_dir = Path(self.session_temp.name).resolve()
        self.scratchpad = self.session_dir / 'scratchpad'
        self.scratchpad.mkdir()
        (self.session_dir / 'tasks').mkdir()
        self.marker = self.scratchpad / hook.MARKER_NAME

        # A separate directory that is not under the session directory at all.
        self.outside_session_temp = tempfile.TemporaryDirectory()
        self.outside_session_dir = Path(self.outside_session_temp.name).resolve()

        # A fake global ~/.claude, isolated from the real home directory.
        self.home_temp = tempfile.TemporaryDirectory()
        self.fake_home = Path(self.home_temp.name).resolve()
        self.fake_claude_home = self.fake_home / '.claude'
        (self.fake_claude_home / 'projects' / 'x' / 'memory').mkdir(parents=True)
        (self.fake_home / '.claude-other').mkdir()
        global_roots_patcher = patch.object(hook, 'GLOBAL_READ_ROOTS', (self.fake_claude_home,))
        global_roots_patcher.start()
        self.addCleanup(global_roots_patcher.stop)

    def tearDown(self) -> None:
        self.temp.cleanup()
        self.home_temp.cleanup()
        self.session_temp.cleanup()
        self.outside_session_temp.cleanup()

    def _run(self, handler, payload: dict) -> dict:
        def fake_run(command, **_):
            self.assertEqual(command[:3], ['git', '-C', str(self.root)])
            return SimpleNamespace(returncode=0, stdout=f'{self.root}\n', stderr='')

        with patch.object(subprocess, 'run', fake_run):
            return handler(payload)

    def _edit_payload(self, file_path: str, *, armed: bool, root_call: bool = True) -> dict:
        if armed:
            self.marker.touch()
        payload = {
            'tool_name': 'Edit',
            'tool_input': {'file_path': file_path},
            'cwd': str(self.root),
            'scratchpad_dir': str(self.scratchpad),
        }
        if not root_call:
            payload.update(agent_id='sub-1', agent_type='general-purpose')
        return payload

    def _read_payload(
        self,
        tool_name: str,
        path: str | None,
        *,
        armed: bool,
        root_call: bool = True,
        key: str = 'path',
        include_scratchpad_dir: bool = True,
        agent_type: str = 'general-purpose',
    ) -> dict:
        if armed and include_scratchpad_dir:
            self.marker.touch()
        tool_input: dict = {}
        if path is not None:
            tool_input[key] = path
        payload = {
            'tool_name': tool_name,
            'tool_input': tool_input,
            'cwd': str(self.root),
        }
        if include_scratchpad_dir:
            payload['scratchpad_dir'] = str(self.scratchpad)
        if not root_call:
            payload.update(agent_id='sub-1', agent_type=agent_type)
        return payload

    def _bash_payload(
        self,
        command: str,
        *,
        armed: bool,
        root_call: bool = True,
        tool_name: str = 'Bash',
        agent_type: str = 'general-purpose',
    ) -> dict:
        if armed:
            self.marker.touch()
        payload = {
            'tool_name': tool_name,
            'tool_input': {'command': command},
            'cwd': str(self.root),
            'scratchpad_dir': str(self.scratchpad),
        }
        if not root_call:
            payload.update(agent_id='sub-1', agent_type=agent_type)
        return payload

    def _assert_denied(self, result: dict) -> None:
        self.assertEqual(result['hookSpecificOutput']['permissionDecision'], 'deny')

    # SessionStart -------------------------------------------------------

    def test_session_start_arms_marker_and_returns_context(self) -> None:
        result = hook.session_start({'scratchpad_dir': str(self.scratchpad)})
        self.assertTrue(self.marker.exists())
        output = result['hookSpecificOutput']
        self.assertEqual(output['hookEventName'], 'SessionStart')
        self.assertIn('fable-opus-orchestrator', output['additionalContext'])

    def test_send_to_agent_idle_past_cache_lifetime_is_denied(self) -> None:
        hook.agent_stop({'agent_id': 'a1', 'scratchpad_dir': str(self.scratchpad)})
        send = {
            'tool_name': 'SendMessage',
            'tool_input': {'to': 'a1', 'message': 'fix it'},
            'scratchpad_dir': str(self.scratchpad),
        }
        self.assertEqual(hook.guard_send(send), {})
        stops = self.scratchpad / hook.AGENT_STOPS_NAME
        stale = hook.time.time() - hook.AGENT_IDLE_LIMIT_SECONDS - 1
        stops.write_text(json.dumps({'a1': stale}), encoding='utf-8')
        output = hook.guard_send(send)['hookSpecificOutput']
        self.assertEqual(output['permissionDecision'], 'deny')
        self.assertIn('fresh agent', output['permissionDecisionReason'])
        # An agent with no recorded stop (still running, or unknown) is not blocked.
        send['tool_input']['to'] = 'other'
        self.assertEqual(hook.guard_send(send), {})

    def test_session_start_without_scratchpad_still_returns_context(self) -> None:
        result = hook.session_start({})
        self.assertFalse(self.marker.exists())
        self.assertIn('additionalContext', result['hookSpecificOutput'])

    def test_session_start_is_idempotent(self) -> None:
        hook.session_start({'scratchpad_dir': str(self.scratchpad)})
        hook.session_start({'scratchpad_dir': str(self.scratchpad)})
        self.assertTrue(self.marker.exists())

    def test_skill_arm_still_arms_as_fallback(self) -> None:
        hook.skill_arm({
            'tool_input': {'skill': 'fable-opus-orchestrator'},
            'scratchpad_dir': str(self.scratchpad),
        })
        self.assertTrue(self.marker.exists())

    def test_skill_arm_ignores_other_skills(self) -> None:
        hook.skill_arm({
            'tool_input': {'skill': 'unrelated-skill'},
            'scratchpad_dir': str(self.scratchpad),
        })
        self.assertFalse(self.marker.exists())

    # guard-edit ---------------------------------------------------------

    def test_edit_under_src_server_is_denied(self) -> None:
        payload = self._edit_payload(str(self.root / 'fe' / 'src' / 'server' / 'foo.ts'), armed=True)
        self._assert_denied(self._run(hook.guard_edit, payload))

    def test_edit_under_src_app_is_denied(self) -> None:
        payload = self._edit_payload('fe/src/app/library/page.tsx', armed=True)
        self._assert_denied(self._run(hook.guard_edit, payload))

    def test_edit_under_src_components_is_denied(self) -> None:
        payload = self._edit_payload('fe/src/components/sign-out-button.tsx', armed=True)
        self._assert_denied(self._run(hook.guard_edit, payload))

    def test_edit_of_root_config_is_allowed(self) -> None:
        payload = self._edit_payload(str(self.root / 'package.json'), armed=True)
        self.assertEqual(self._run(hook.guard_edit, payload), {})

    def test_edit_under_drizzle_is_denied(self) -> None:
        payload = self._edit_payload(str(self.root / 'be' / 'migrations' / 'a.ts'), armed=True)
        self._assert_denied(self._run(hook.guard_edit, payload))

    def test_relative_source_path_is_denied(self) -> None:
        payload = self._edit_payload('fe/src/server/keywords.ts', armed=True)
        self._assert_denied(self._run(hook.guard_edit, payload))

    def test_edit_under_scripts_is_denied(self) -> None:
        payload = self._edit_payload('be/app/seed.ts', armed=True)
        self._assert_denied(self._run(hook.guard_edit, payload))

    def test_edit_under_tests_is_denied(self) -> None:
        payload = self._edit_payload('be/tests/unit/a.test.ts', armed=True)
        self._assert_denied(self._run(hook.guard_edit, payload))

    def test_docs_edit_is_allowed(self) -> None:
        payload = self._edit_payload(str(self.root / 'docs' / 'plan.md'), armed=True)
        self.assertEqual(self._run(hook.guard_edit, payload), {})

    def test_agents_md_edit_is_allowed(self) -> None:
        payload = self._edit_payload(str(self.root / 'AGENTS.md'), armed=True)
        self.assertEqual(self._run(hook.guard_edit, payload), {})

    def test_source_edit_allowed_when_disarmed(self) -> None:
        payload = self._edit_payload(str(self.root / 'fe' / 'src' / 'server' / 'foo.ts'), armed=False)
        self.assertEqual(self._run(hook.guard_edit, payload), {})

    def test_source_edit_allowed_for_subagent(self) -> None:
        payload = self._edit_payload(
            str(self.root / 'fe' / 'src' / 'server' / 'foo.ts'), armed=True, root_call=False
        )
        self.assertEqual(self._run(hook.guard_edit, payload), {})

    def test_notebook_path_is_read(self) -> None:
        self.marker.touch()
        payload = {
            'tool_name': 'NotebookEdit',
            'tool_input': {'notebook_path': str(self.root / 'fe' / 'src' / 'server' / 'a.ipynb')},
            'cwd': str(self.root),
            'scratchpad_dir': str(self.scratchpad),
        }
        self._assert_denied(self._run(hook.guard_edit, payload))

    def test_unguarded_tool_is_ignored(self) -> None:
        payload = self._edit_payload(str(self.root / 'fe' / 'src' / 'server' / 'foo.ts'), armed=True)
        payload['tool_name'] = 'Read'
        self.assertEqual(hook.guard_edit(payload), {})

    # guard-read: fe/ and be/ are blocked --

    def test_read_under_src_server_is_denied(self) -> None:
        payload = self._read_payload(
            'Read', str(self.root / 'fe' / 'src' / 'server' / 'foo.ts'), armed=True, key='file_path'
        )
        self._assert_denied(self._run(hook.guard_read, payload))

    def test_relative_read_under_src_server_is_denied(self) -> None:
        payload = self._read_payload(
            'Read', 'fe/src/server/keywords.ts', armed=True, key='file_path'
        )
        self._assert_denied(self._run(hook.guard_read, payload))

    def test_read_directly_under_src_is_denied(self) -> None:
        payload = self._read_payload(
            'Read', str(self.root / 'fe' / 'src' / 'instrumentation.ts'), armed=True, key='file_path'
        )
        self._assert_denied(self._run(hook.guard_read, payload))

    def test_read_traversal_into_src_is_denied(self) -> None:
        payload = self._read_payload(
            'Read', '.claude/../fe/src/server/a.ts', armed=True, key='file_path'
        )
        self._assert_denied(self._run(hook.guard_read, payload))

    def test_read_under_drizzle_is_denied(self) -> None:
        payload = self._read_payload(
            'Read', str(self.root / 'be' / 'migrations' / 'a.ts'), armed=True, key='file_path'
        )
        self._assert_denied(self._run(hook.guard_read, payload))

    def test_grep_with_path_src_is_denied(self) -> None:
        payload = self._read_payload('Grep', str(self.root / 'fe' / 'src'), armed=True)
        self._assert_denied(self._run(hook.guard_read, payload))

    def test_grep_without_path_key_is_denied(self) -> None:
        # An unscoped Grep/Glob would sweep fe/ and be/ too, so it is denied outright.
        payload = self._read_payload('Grep', None, armed=True)
        self._assert_denied(self._run(hook.guard_read, payload))

    def test_glob_with_path_src_is_denied(self) -> None:
        payload = self._read_payload('Glob', str(self.root / 'fe' / 'src'), armed=True)
        self._assert_denied(self._run(hook.guard_read, payload))

    def test_read_under_scripts_is_denied(self) -> None:
        for path in (
            str(self.root / 'be' / 'app' / 'run.ts'),
            'be/app/user-create.ts',
        ):
            with self.subTest(path=path):
                payload = self._read_payload('Read', path, armed=True, key='file_path')
                self._assert_denied(self._run(hook.guard_read, payload))

    def test_grep_and_glob_with_path_scripts_are_denied(self) -> None:
        for tool in ('Grep', 'Glob'):
            with self.subTest(tool=tool):
                payload = self._read_payload(tool, 'be/app', armed=True)
                self._assert_denied(self._run(hook.guard_read, payload))

    def test_read_grep_and_glob_under_tests_are_denied(self) -> None:
        for tool, path, key in (
            ('Read', str(self.root / 'be' / 'tests' / 'unit' / 'a.test.ts'), 'file_path'),
            ('Grep', 'be/tests', 'path'),
            ('Glob', 'be/tests/unit', 'path'),
        ):
            with self.subTest(tool=tool):
                payload = self._read_payload(tool, path, armed=True, key=key)
                self._assert_denied(self._run(hook.guard_read, payload))

    def test_read_under_tests_lookalike_dir_is_allowed(self) -> None:
        payload = self._read_payload(
            'Read', str(self.root / 'be-old' / 'x.ts'), armed=True, key='file_path'
        )
        self.assertEqual(self._run(hook.guard_read, payload), {})

    # guard-read: everything else in the repo is allowed --------------------

    def test_docs_specs_read_is_allowed(self) -> None:
        payload = self._read_payload(
            'Read',
            str(self.root / 'docs' / 'specs' / 'a.md'),
            armed=True,
            key='file_path',
        )
        self.assertEqual(self._run(hook.guard_read, payload), {})

    def test_agents_md_read_is_allowed(self) -> None:
        payload = self._read_payload(
            'Read', str(self.root / 'AGENTS.md'), armed=True, key='file_path'
        )
        self.assertEqual(self._run(hook.guard_read, payload), {})

    def test_read_of_relative_claude_settings_is_allowed(self) -> None:
        payload = self._read_payload('Read', '.claude/settings.json', armed=True, key='file_path')
        self.assertEqual(self._run(hook.guard_read, payload), {})

    def test_read_under_docs_plans_is_allowed(self) -> None:
        payload = self._read_payload(
            'Read', 'docs/plans/p.md', armed=True, key='file_path'
        )
        self.assertEqual(self._run(hook.guard_read, payload), {})

    def test_read_under_src_lookalike_dirs_is_allowed(self) -> None:
        # Component-wise prefix match: fe-old/ and fex/ are not fe/.
        payload = self._read_payload(
            'Read', str(self.root / 'fe-old' / 'x.ts'), armed=True, key='file_path'
        )
        self.assertEqual(self._run(hook.guard_read, payload), {})
        payload = self._read_payload(
            'Read', str(self.root / 'fex' / 'x.ts'), armed=True, key='file_path'
        )
        self.assertEqual(self._run(hook.guard_read, payload), {})

    def test_read_under_drizzle_lookalike_dir_is_allowed(self) -> None:
        # Component-wise prefix match: be-old/ is not be/.
        payload = self._read_payload(
            'Read', str(self.root / 'be-old' / 'x.ts'), armed=True, key='file_path'
        )
        self.assertEqual(self._run(hook.guard_read, payload), {})

    def test_read_under_scripts_lookalike_dir_is_allowed(self) -> None:
        # Component-wise prefix match: be-old/ is not be/.
        payload = self._read_payload(
            'Read', str(self.root / 'be-old' / 'x.ts'), armed=True, key='file_path'
        )
        self.assertEqual(self._run(hook.guard_read, payload), {})

    def test_grep_with_path_outside_src_is_allowed(self) -> None:
        payload = self._read_payload('Grep', str(self.root / 'docs'), armed=True)
        self.assertEqual(self._run(hook.guard_read, payload), {})

    def test_glob_with_allowed_relative_path_is_allowed(self) -> None:
        payload = self._read_payload('Glob', '.agents', armed=True)
        self.assertEqual(self._run(hook.guard_read, payload), {})

    # guard-read: bypasses unaffected by the denylist rewrite ---------------

    def test_named_read_allowed_for_any_subagent(self) -> None:
        # Edit refuses a file the agent has not Read, so writers keep Read.
        for agent_type in ('sonnet-high', 'opus-medium', 'haiku-xhigh'):
            with self.subTest(agent_type=agent_type):
                payload = self._read_payload(
                    'Read', str(self.root / 'fe' / 'src' / 'server' / 'foo.ts'), armed=True,
                    root_call=False, key='file_path', agent_type=agent_type,
                )
                self.assertEqual(self._run(hook.guard_read, payload), {})

    def test_source_search_denied_for_non_explorer_subagent(self) -> None:
        for agent_type in ('sonnet-high', 'opus-medium', 'Explore'):
            for tool, path in (('Grep', None), ('Glob', str(self.root / 'fe' / 'src')), ('Grep', 'be/tests')):
                with self.subTest(agent_type=agent_type, tool=tool, path=path):
                    payload = self._read_payload(
                        tool, path, armed=True, root_call=False, agent_type=agent_type
                    )
                    self._assert_denied(self._run(hook.guard_read, payload))

    def test_source_search_allowed_for_explorer_and_disarmed_subagent(self) -> None:
        for tool, path in (('Grep', None), ('Glob', str(self.root / 'fe' / 'src'))):
            with self.subTest(tool=tool):
                self.marker.unlink(missing_ok=True)  # an armed payload leaves it behind
                payload = self._read_payload(
                    tool, path, armed=False, root_call=False, agent_type='sonnet-high'
                )
                self.assertEqual(self._run(hook.guard_read, payload), {})
                payload = self._read_payload(
                    tool, path, armed=True, root_call=False, agent_type='haiku-xhigh'
                )
                self.assertEqual(self._run(hook.guard_read, payload), {})

    def test_non_source_search_allowed_for_subagent(self) -> None:
        payload = self._read_payload(
            'Grep', 'docs', armed=True, root_call=False, agent_type='sonnet-high'
        )
        self.assertEqual(self._run(hook.guard_read, payload), {})

    def test_read_allowed_when_disarmed(self) -> None:
        payload = self._read_payload('Read', str(self.root / 'fe' / 'src' / 'server' / 'foo.ts'), armed=False)
        self.assertEqual(self._run(hook.guard_read, payload), {})
        payload = self._read_payload('Grep', None, armed=False)
        self.assertEqual(self._run(hook.guard_read, payload), {})
        payload = self._read_payload('Glob', str(self.root / 'fe' / 'src'), armed=False)
        self.assertEqual(self._run(hook.guard_read, payload), {})

    def test_unguarded_tool_is_ignored_by_guard_read(self) -> None:
        payload = self._bash_payload('npm test', armed=True)
        self.assertEqual(self._run(hook.guard_read, payload), {})

    # guard-read global ~/.claude -------------------------------------------

    def test_read_of_global_claude_md_is_allowed(self) -> None:
        payload = self._read_payload(
            'Read', str(self.fake_claude_home / 'CLAUDE.md'), armed=True, key='file_path'
        )
        self.assertEqual(self._run(hook.guard_read, payload), {})

    def test_read_of_global_memory_file_is_allowed(self) -> None:
        payload = self._read_payload(
            'Read',
            str(self.fake_claude_home / 'projects' / 'x' / 'memory' / 'MEMORY.md'),
            armed=True,
            key='file_path',
        )
        self.assertEqual(self._run(hook.guard_read, payload), {})

    def test_read_of_claude_other_lookalike_home_dir_is_allowed(self) -> None:
        # Not in GLOBAL_READ_ROOTS (fake_home/.claude), but also not under the repo's
        # source directories, and the repo root IS resolvable here -- so under
        # the denylist policy this is simply some other file: allowed, not denied.
        payload = self._read_payload(
            'Read', str(self.fake_home / '.claude-other' / 'x.md'), armed=True, key='file_path'
        )
        self.assertEqual(self._run(hook.guard_read, payload), {})

    def test_read_of_home_file_outside_dot_claude_is_allowed(self) -> None:
        payload = self._read_payload(
            'Read', str(self.fake_home / 'notes.md'), armed=True, key='file_path'
        )
        self.assertEqual(self._run(hook.guard_read, payload), {})

    def test_global_path_allowed_even_when_repo_root_cannot_be_determined(self) -> None:
        def fake_run(command, **_):
            self.assertEqual(command[:3], ['git', '-C', str(self.root)])
            return SimpleNamespace(returncode=1, stdout='', stderr='not a git repo')

        payload = self._read_payload(
            'Read', str(self.fake_claude_home / 'CLAUDE.md'), armed=True, key='file_path'
        )
        with patch.object(subprocess, 'run', fake_run):
            self.assertEqual(hook.guard_read(payload), {})

    # guard-read session scratchpad ------------------------------------------

    def test_read_under_scratchpad_is_allowed(self) -> None:
        payload = self._read_payload(
            'Read', str(self.scratchpad / 'notes.md'), armed=True, key='file_path'
        )
        self.assertEqual(self._run(hook.guard_read, payload), {})

    def test_read_under_session_parent_tasks_dir_is_allowed(self) -> None:
        payload = self._read_payload(
            'Read', str(self.session_dir / 'tasks' / 'out.txt'), armed=True, key='file_path'
        )
        self.assertEqual(self._run(hook.guard_read, payload), {})

    def test_read_outside_session_dir_is_allowed_since_it_is_not_src(self) -> None:
        # Under the source denylist, a path that is neither in a
        # global/session root nor under the repo's blocked prefixes is simply
        # allowed -- the session-root check is only ever an extra allowance,
        # never an extra denial.
        payload = self._read_payload(
            'Read', str(self.outside_session_dir / 'x.md'), armed=True, key='file_path'
        )
        self.assertEqual(self._run(hook.guard_read, payload), {})

    def test_scratchpad_path_without_scratchpad_dir_is_allowed_because_disarmed(self) -> None:
        # With no scratchpad_dir at all, _marker_path is None, so the guard cannot tell
        # whether the session is armed and treats the call as disarmed -- not a denial
        # decided by the session-root check. This documents that actual behavior rather
        # than forcing a denial the hook does not produce.
        payload = self._read_payload(
            'Read',
            str(self.scratchpad / 'notes.md'),
            armed=True,
            key='file_path',
            include_scratchpad_dir=False,
        )
        self.assertEqual(self._run(hook.guard_read, payload), {})

    # guard-bash ---------------------------------------------------------

    def test_npm_test_is_denied(self) -> None:
        self._assert_denied(hook.guard_bash(self._bash_payload('npm test', armed=True)))

    def test_npm_run_build_is_denied(self) -> None:
        self._assert_denied(
            hook.guard_bash(self._bash_payload('cd docs && npm run build', armed=True))
        )

    def test_project_gate_commands_are_denied(self) -> None:
        for command in (
            'npm run check',
            'npm run test:e2e -- tests/e2e/sign-in.spec.ts',
            'npm run --silent lint',
            'npx playwright test',
            'npx --no-install eslint .',
            'npx next build',
            'npm --prefix fe run check',
            'make check',
            'make -j2 check-be',
            'cd be && uv run pytest -q',
            'uv run --directory be ruff check .',
            'uv run mypy .',
            'uv run python -m pytest',
            'npx openapi-typescript be/openapi.json --check',
            'source ~/.nvm/nvm.sh && nvm use 24 && npm run check 2>&1 | tail -n 25',
        ):
            with self.subTest(command=command):
                self._assert_denied(hook.guard_bash(self._bash_payload(command, armed=True)))

    def test_command_position_forms_are_denied(self) -> None:
        for command in (
            'CI=true npm test',
            'git status; npx tsc --noEmit',
            'cd docs\nnpx vitest run a.test.ts',
            # A command after a heredoc still counts; only the heredoc body is text.
            "cat <<'EOF' > notes.md\nx\nEOF\nnpm run lint",
        ):
            with self.subTest(command=command):
                self._assert_denied(hook.guard_bash(self._bash_payload(command, armed=True)))

    def test_commands_that_only_mention_build_or_test_are_allowed(self) -> None:
        for command in (
            "git commit -F - -- AGENTS.md <<'EOF'\n"
            "Deny the root's npm run build and npm test\n\n"
            "npm test still runs in CI.\nEOF\ngit push origin feature/x",
            'git commit -m "Fix the npm test flake; npx vitest passes"',
            'grep -E "jest|vitest" package.json',
            'cat vitest.config.mts',
            'npm run db:up',
            'npm run dev',
            'make dev',
            'make seed',
            'cd be && uv run python -m app.cli seed',
        ):
            with self.subTest(command=command):
                self.assertEqual(hook.guard_bash(self._bash_payload(command, armed=True)), {})

    def test_unrelated_command_is_allowed(self) -> None:
        self.assertEqual(hook.guard_bash(self._bash_payload('git status', armed=True)), {})

    # guard-bash: shell search of source ----------------------------------

    def test_shell_search_of_source_is_denied(self) -> None:
        for tool_name, command in (
            ('Bash', 'rg listKeywords fe/src/server'),
            ('Bash', 'grep -rn foo fe/src'),
            ('Bash', 'grep -rn foo .'),
            ('Bash', 'rg foo'),
            ('Bash', 'find . -name "*.ts"'),
            ('Bash', 'git grep foo'),
            ('Bash', 'git ls-files fe/src/server'),
            ('Bash', 'git -C be/tests grep foo'),
            ('Bash', 'ls fe/src/server'),
            ('Bash', 'cd fe/src/server && ls'),
            ('Bash', 'echo x; rg -l foo be/tests'),
            ('Bash', 'rg foo "be/migrations/a b"'),
            ('Bash', 'ls fe/src/server/**/*.ts'),
            ('PowerShell', 'Get-ChildItem -Recurse -Path fe/src -Filter *.ts'),
            ('PowerShell', 'Select-String -Path fe/src/server/*.ts -Pattern foo'),
            ('PowerShell', 'gci -r | Select-String foo'),
            ('PowerShell', 'dir /s be/app'),
        ):
            for agent_type in ('sonnet-high', 'opus-medium'):
                with self.subTest(command=command, agent_type=agent_type):
                    payload = self._bash_payload(
                        command, armed=True, root_call=False, tool_name=tool_name,
                        agent_type=agent_type,
                    )
                    self._assert_denied(self._run(hook.guard_bash, payload))
            with self.subTest(command=command, caller='root'):
                payload = self._bash_payload(command, armed=True, tool_name=tool_name)
                self._assert_denied(self._run(hook.guard_bash, payload))

    def test_shell_commands_that_do_not_explore_source_are_allowed(self) -> None:
        (self.root / 'package.json').write_text('{}', encoding='utf-8')
        (self.root / 'AGENTS.md').write_text('x', encoding='utf-8')
        for command in (
            'git status | grep foo',
            'git diff | rg foo',
            'grep -E "jest|vitest" package.json',
            'rg foo docs',
            'grep -rn foo .claude AGENTS.md',
            'ls',
            'find docs -name "*.md"',
            'git commit -m "rg foo fe/src"',
            'git diff -- fe/src/server',
            'cd docs && rg foo',
        ):
            with self.subTest(command=command):
                payload = self._bash_payload(
                    command, armed=True, root_call=False, agent_type='sonnet-high'
                )
                self.assertEqual(self._run(hook.guard_bash, payload), {})

    def test_directory_name_used_as_pattern_is_allowed(self) -> None:
        # fe and be are ordinary words: a search for one of them
        # outside the source directories is not a search of that directory.
        (self.root / 'package.json').write_text('{}', encoding='utf-8')
        for command in (
            'grep -n fe package.json',
            'grep -rn be docs',
            'rg be docs package.json',
            'find .claude -name be',
            'grep -e fe package.json',
            'grep -nE "be|\\"fe|x/ \'be\'" package.json',
        ):
            with self.subTest(command=command):
                payload = self._bash_payload(command, armed=True)
                self.assertEqual(self._run(hook.guard_bash, payload), {})

    def test_pattern_does_not_hide_a_searched_source_directory(self) -> None:
        for command in (
            'grep -n foo fe/src/server/a.ts',
            'grep -rn -e foo be/app',
            'rg --files be/tests',
            'rg be',
            'find docs be/migrations -name "*.sql"',
            'find -L fe/src -type f',
        ):
            with self.subTest(command=command):
                self._assert_denied(
                    self._run(hook.guard_bash, self._bash_payload(command, armed=True))
                )

    def test_same_named_directory_elsewhere_is_allowed(self) -> None:
        # The working directory decides which directory is meant.
        skill = self.root / '.claude' / 'skills' / 'fable-opus-orchestrator'
        (skill / 'be').mkdir()
        command = 'cd .claude/skills/fable-opus-orchestrator && ls be'
        self.assertEqual(
            self._run(hook.guard_bash, self._bash_payload(command, armed=True)), {}
        )

    def test_shell_read_of_named_source_file(self) -> None:
        # Subagents may read a named file, as with Read; the root may not.
        command = 'cat fe/src/server/a.ts'
        payload = self._bash_payload(
            command, armed=True, root_call=False, agent_type='sonnet-high'
        )
        self.assertEqual(self._run(hook.guard_bash, payload), {})
        self._assert_denied(self._run(hook.guard_bash, self._bash_payload(command, armed=True)))

    def test_shell_search_allowed_for_explorer_and_when_disarmed(self) -> None:
        payload = self._bash_payload(
            'rg foo fe/src', armed=False, root_call=False, agent_type='sonnet-high'
        )
        self.assertEqual(self._run(hook.guard_bash, payload), {})
        payload = self._bash_payload(
            'rg foo fe/src', armed=True, root_call=False, agent_type='haiku-xhigh'
        )
        self.assertEqual(self._run(hook.guard_bash, payload), {})

    def test_build_command_allowed_for_subagent(self) -> None:
        payload = self._bash_payload('npm test', armed=True, root_call=False)
        self.assertEqual(hook.guard_bash(payload), {})

    def test_build_command_allowed_when_disarmed(self) -> None:
        self.assertEqual(hook.guard_bash(self._bash_payload('npm test', armed=False)), {})

    # guard-agent --------------------------------------------------------

    def _agent_payload(self, tool_input: dict, *, armed: bool, root_call: bool = True) -> dict:
        if armed:
            self.marker.touch()
        payload = {
            'tool_name': 'Agent',
            'tool_input': {'description': 'd', 'prompt': 'p', **tool_input},
            'cwd': str(self.root),
            'scratchpad_dir': str(self.scratchpad),
        }
        if not root_call:
            payload.update(agent_id='sub-1', agent_type='general-purpose')
        return payload

    def test_agent_on_haiku_outside_haiku_xhigh_is_denied(self) -> None:
        cases = (('haiku', None), ('Haiku', 'Explore'), ('haiku', 'sonnet-high'))
        for model, subagent_type in cases:
            with self.subTest(model=model, subagent_type=subagent_type):
                tool_input = {'model': model}
                if subagent_type:
                    tool_input['subagent_type'] = subagent_type
                self._assert_denied(hook.guard_agent(self._agent_payload(tool_input, armed=True)))

    def test_haiku_xhigh_on_haiku_is_allowed_for_every_caller(self) -> None:
        tool_input = {'model': 'haiku', 'subagent_type': 'haiku-xhigh'}
        for armed, root_call in ((True, True), (True, False), (False, True)):
            with self.subTest(armed=armed, root_call=root_call):
                payload = self._agent_payload(tool_input, armed=armed, root_call=root_call)
                self.assertEqual(hook.guard_agent(payload), {})

    def test_agent_without_model_is_denied(self) -> None:
        # Explore and other built-in types can default to Haiku when no model is passed.
        for tool_input in ({'subagent_type': 'Explore'}, {}, {'model': ''}):
            with self.subTest(tool_input=tool_input):
                payload = self._agent_payload(tool_input, armed=True)
                self._assert_denied(hook.guard_agent(payload))

    def test_effort_tier_with_matching_model_is_allowed(self) -> None:
        for subagent_type, model in hook.AGENT_TIERS.items():
            with self.subTest(subagent_type=subagent_type):
                payload = self._agent_payload(
                    {'model': model, 'subagent_type': subagent_type}, armed=True
                )
                self.assertEqual(hook.guard_agent(payload), {})

    def test_tier_with_other_model_is_denied(self) -> None:
        # The call's model overrides the definition's, so this would run Opus at xhigh effort.
        cases = (('haiku-xhigh', 'opus'), ('haiku-xhigh', 'sonnet'), ('sonnet-high', 'opus'))
        for subagent_type, model in cases:
            with self.subTest(subagent_type=subagent_type):
                payload = self._agent_payload(
                    {'model': model, 'subagent_type': subagent_type}, armed=True
                )
                self._assert_denied(hook.guard_agent(payload))

    def test_non_tier_agent_type_is_denied_for_the_armed_root(self) -> None:
        # Built-in types carry no effort and would inherit the session's effort.
        # opus-high and sonnet-low were retired: Opus runs only at medium effort, and
        # haiku-xhigh took over sonnet-low's mechanical work.
        retired = ('opus-high', 'sonnet-low', 'sonnet-medium')
        for subagent_type in ('Explore', 'general-purpose', 'claude-code-guide', *retired, None):
            with self.subTest(subagent_type=subagent_type):
                tool_input = {'model': 'sonnet'}
                if subagent_type:
                    tool_input['subagent_type'] = subagent_type
                self._assert_denied(hook.guard_agent(self._agent_payload(tool_input, armed=True)))

    def test_agent_definitions_match_the_tier_table(self) -> None:
        agents_dir = Path(hook.__file__).resolve().parents[3] / 'agents'
        allowed_effort = {'haiku': {'xhigh'}, 'sonnet': {'high'}, 'opus': {'medium'}}
        for subagent_type, model in hook.AGENT_TIERS.items():
            with self.subTest(subagent_type=subagent_type):
                text = (agents_dir / f'{subagent_type}.md').read_text(encoding='utf-8')
                front = dict(
                    line.split(': ', 1) for line in text.split('---')[1].strip().splitlines()
                )
                self.assertEqual(front['name'], subagent_type)
                self.assertEqual(front['model'], model)
                self.assertIn(front['effort'], allowed_effort[model])
                self.assertEqual(subagent_type, f"{model}-{front['effort']}")

    def test_web_fetch_agent_is_allowed(self) -> None:
        # It only reads public pages and never touches source.
        payload = self._agent_payload({'subagent_type': 'web-fetch'}, armed=True)
        self.assertEqual(hook.guard_agent(payload), {})

    def test_fork_without_model_is_allowed(self) -> None:
        payload = self._agent_payload({'subagent_type': 'fork'}, armed=True)
        self.assertEqual(hook.guard_agent(payload), {})

    def test_explicit_haiku_is_denied_for_subagents_and_disarmed_sessions(self) -> None:
        self._assert_denied(hook.guard_agent(self._agent_payload({'model': 'haiku'}, armed=False)))
        self._assert_denied(
            hook.guard_agent(self._agent_payload({'model': 'haiku'}, armed=True, root_call=False))
        )

    def test_omitted_model_is_allowed_for_subagents_and_disarmed_sessions(self) -> None:
        self.assertEqual(hook.guard_agent(self._agent_payload({}, armed=False)), {})
        self.assertEqual(hook.guard_agent(self._agent_payload({}, armed=True, root_call=False)), {})

    # main ---------------------------------------------------------------

    def test_unknown_mode_is_unregistered(self) -> None:
        self.assertEqual(hook.MODES.get('nope'), None)

    def test_modes_are_registered(self) -> None:
        self.assertEqual(
            sorted(hook.MODES),
            [
                'agent-stop',
                'guard-agent',
                'guard-bash',
                'guard-edit',
                'guard-read',
                'guard-send',
                'session-start',
                'skill-arm',
            ],
        )

    def test_output_is_json_serialisable(self) -> None:
        result = hook.session_start({'scratchpad_dir': str(self.scratchpad)})
        json.dumps(result)


if __name__ == '__main__':
    unittest.main()
