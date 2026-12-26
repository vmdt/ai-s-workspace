---
name: project-status
description: Tracks specs, plans, implementation, check results and token usage per task and per agent run in docs/project-status/, with a Kanban board. Use when saving a spec or plan, starting, resuming, handing off or finishing implementation, recording a blocker, before dispatching subagents for tracked work, or when asked about project progress, what is in flight or left to do, whether something is really done, or how many tokens a task or agent used. Also in Vietnamese, for example "tiến độ dự án", "đang làm dở gì", "task này xong chưa", "tốn bao nhiêu token".
---

# Project Status

Every tracked piece of work has one stable ID. Its status, artifacts, verification and token usage are stored under `docs/project-status/`, so a new session, or a person, can see what is in flight, what proves it is finished and what it cost.

The scripts are the only writers. They validate, write atomically and keep the index, details and ledgers in agreement; a hand edit breaks that.

Run commands from the repository root. `S` below stands for `.claude/skills/project-status/scripts`. How tracking is wired into this repository, and how to repair it, is in [setup](references/setup.md).

To answer a question about progress, read `status.json` and, for detail, `tasks/<id>.json`; nothing needs to be written.

## Workflow

| Moment | Do |
| --- | --- |
| Starting or resuming work | `python3 S/usage.py focus <id> --from-start` |
| Spec saved | apply status `spec`, attach the spec path |
| Plan saved | apply status `plan`, attach the plan path |
| Dispatching a subagent | put `Tracking ID: <id>#<step>` on its own line in the prompt |
| Handing off unfinished work | apply `implementing` with a one-line next action |
| Requested work written | apply `implemented` |
| Required checks pass | apply `done` with evidence and a completion note |
| Cannot continue | apply `blocked` with the reason and next action |
| Work abandoned | apply `cancelled` with the reason |

Skip stages the work does not need. Reading or discussing work creates no item.

Reuse the ID in `**Tracking ID:** <id>` from the spec or plan. For new work, choose a unique lowercase slug and write that line into the artifact. Do not merge separate work because the titles look alike.

### In this repository

- **ID:** the `<name>` in `docs/specs/YYYY-MM-DD-<name>.md`, for example `sign-in`. A spec and its plan share it. Put the line under the title. The shared architecture document belongs to no single task and carries no ID.
- **Title:** in English, with the story ID when there is one: `Sign in to a private workspace (US-CAP-01)`. Notion stays the backlog and owns priorities; this tracker records what happened in the repository. Neither updates the other, so change Notion only when the user asks.
- **Approval is not a status.** `spec` and `plan` mean saved. AGENTS.md still requires the user's approval before the next stage, so say in `summary` whether it is given: `Plan saved; waiting for approval.`
- **Required check:** `make check`. The root may not run it, so take the result from the `haiku-xhigh` gate runner's report: exact command, exit status, summary lines. This applies to work outside `fe/` and `be/` too; without that run it stays `implemented`.
- **Who writes:** the root session. Subagents follow their brief and never run `tracker.py`.
- **Commits:** tracking files go into the same commit as the work they describe, when a commit is authorized. Record `done` before the last commit of a task. The hooks may change `usage/` again afterwards; leave that for the next commit instead of making one for it.

The process skills listed in `skills-lock.json` are not edited here, so nothing in them mentions tracking. Record these moments yourself:

| After | Record |
| --- | --- |
| `brainstorming` saved the spec | `spec` |
| `writing-plans` saved the plan | `plan` |
| `fable-opus-orchestrator` starts on a plan | focus, then `implementing` |
| its last writer and test writer are finished | `implemented` |
| its final review and `make check` passed | `done` |
| `finishing-a-development-branch` merged or kept the branch | nothing new; update `summary` if it says where the code is |

## Record a change

1. Read `revision` from `docs/project-status/status.json`.
2. Pass the change on standard input, so no temporary file is left behind. Include `id`, `source` (the skill or agent recording it), `note`, and only the fields that change. New items also need `title` and `status`.

```bash
python3 .claude/skills/project-status/scripts/tracker.py apply --change-file - --expected-revision <revision> <<'JSON'
{
  "id": "customer-search",
  "title": "Customer search",
  "status": "plan",
  "summary": "Plan saved; waiting for approval.",
  "artifacts": [{"kind": "plan", "path": "docs/plans/2026-01-05-customer-search.md"}],
  "source": "writing-plans",
  "note": "Plan saved"
}
JSON
```

On a revision conflict, read the index again and reapply the intended change; someone else wrote in between. Only the coordinating agent writes tracking data; subagents report to it. See [the data contract](references/data-contract.md) for every field.

## Completion

`implemented` means the work is written. `done` means it is proven: every command in the index's `requiredChecks` has a current `passed` result in `verification`, no recorded check is failing, and `completionNote` says what was accepted. Record only checks that actually ran, with their real result. A failed check keeps the item at `implemented`. Returning a finished item to `spec`, `plan` or `implementing` clears its evidence, because the old results no longer describe the code. `done` does not mean merged or deployed.

## Token usage

Usage is read from Claude Code's own transcripts and stored per agent run. Nobody types token numbers: never estimate one or copy one from an agent's message.

A run belongs to the first of these that applies:

1. A correction made with `usage.py assign`.
2. The `Tracking ID:` line in its dispatch prompt.
3. The task of the agent that dispatched it.
4. The session's focus when it started.

The main session's own tokens follow its focus. `--from-start` also counts what the session did before its first focus, such as reading the plan; leave it out if that earlier work was for something else. Focus comes first when work starts, and why each dispatch prompt carries the line: two tasks running in parallel cannot be told apart otherwise. The `#<step>` part is optional and names the plan task, for example `Tracking ID: customer-search#task-2`.

```bash
python3 S/usage.py focus <id>                # switch to another task
python3 S/usage.py focus --clear             # stop counting, for example before unrelated work
python3 S/usage.py status                    # sync, then show the focus and unattributed runs
python3 S/usage.py report                    # all tasks
python3 S/usage.py report <id>               # each agent run, then by model, agent type and step
python3 S/usage.py assign <agent-id> <id>#<step>
```

`apply` syncs usage, and applying `done` or `cancelled` ends the focus, so the closing reply is not counted. The hooks sync whenever an agent or the session stops. Before reporting usage for a finished task, run `status`: a mistyped tracking ID is listed there rather than guessed.

When reporting numbers, keep output, new input and cache reads apart. Cache reads usually dominate the total and cost far less, so the total alone misleads. Read [token usage](references/token-usage.md) before comparing the figures with a bill or explaining a gap.

## Board and data safety

Open `docs/project-status/index.html` through a local server (`python3 -m http.server 8765 --bind 127.0.0.1`), or open the file and choose the `docs/project-status` folder. The board is read-only.

Never store credentials, customer records or raw logs here. Agent descriptions are saved as run labels, so keep customer data out of them.
