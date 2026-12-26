# How tracking is set up in this repository

Adapted on 2026-12-26 from the project owner's [playbook](https://claude.ai/artifact/VRsb7atpCpDGTMA2aVU19J) and its `project-status.skill` kit. Python 3.9 or later is the only requirement.

| Part | Where |
| --- | --- |
| Data and board | `docs/project-status/`, created by `tracker.py init --project ai-study-workspace --check "make check"` |
| Token hooks | `SubagentStop`, `Stop` and `SessionEnd` in `.claude/settings.json`, copied from `assets/hooks.json`. They only record: an error is skipped and never stops an agent |
| Rules for every session | "Project tracking" in `AGENTS.md` |
| Rule for spec and plan files | `.claude/rules/specs-and-plans.md` |
| Rule for dispatch prompts | "Brief a coding subagent" in the `fable-opus-orchestrator` skill |

## Change it

- **Required checks:** run `init` again with the full new list of `--check` options. Finished tasks keep the list they met.
- **Board:** `init` never overwrites it. After editing `assets/index.html`, copy it over `docs/project-status/index.html`.
- **Scripts:** run `python3 -B -m unittest discover -s .claude/skills/project-status/scripts`.

## Check it

1. `tracker.py validate` exits 0.
2. Recording `done` without check results is refused.
3. After an agent whose prompt has the `Tracking ID:` line stops, `usage/<id>.json` lists it with source `marker`.

## Repair it

| Symptom | Cause and fix |
| --- | --- |
| Tokens change only when a status is recorded | The hooks do not run. Check that `python3` exists and that the hooks are in `.claude/settings.json`; a running session may need a restart to load them |
| `usage.py status` lists an agent without a task | No `Tracking ID:` line and no focus, or a mistyped ID: `usage.py assign <agent-id> <id>` |
| The start of a session is missing | Focus was set late without `--from-start` |
| `done` is refused | A required check has no `passed` result, a recorded check fails, or `completionNote` is empty |
| "Index and task details differ" | An interrupted write or a hand edit: run `tracker.py init` as in the table above; if that fails, restore the files from git |
| Merge conflict in `usage/<id>.json` | Keep the runs of both sides, then run `usage.py rollup` |
