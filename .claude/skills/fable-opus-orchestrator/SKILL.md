---
name: fable-opus-orchestrator
description: >
  Use when implementing, migrating, refactoring, reviewing or debugging
  application source in this repository - any multi-file change, UI feature,
  feature port, or codebase investigation. Keeps architecture and acceptance
  with the Fable/Opus root and delegates execution to Haiku (xhigh effort,
  mechanical lookups and gate runs), Sonnet (high effort) or Opus (medium
  effort only) subagents through effort-tier agent types.
  Trigger on: implement, execute the plan, migrate, port, refactor, review the
  source, fix a bug, investigate, add tests, page, screen, form, component,
  dialog, or layout, and on the same requests in Vietnamese.
---

# Fable / Opus Orchestrator

## Core principle

The currently selected Fable or Opus root owns the work as an orchestrator. This skill does not switch the root model. Delegate exploration and mechanical reporting (lookups, listings, short traces, gate runs) to `haiku-xhigh`; implementation of a decided design up to about 10 files, tests and per-task review to `sonnet-high`; and only big or hard work to `opus-medium`. Keep architecture and acceptance with the root.

**Application source** means everything in `fe/` and `be/`. Everything else, such as `docs/`, `AGENTS.md`, `.claude/`, `Makefile` and `compose.yaml`, the root may read and edit itself. Work that touches only those files needs no delegation.

If you are a subagent, this skill does not apply to you: follow your brief.

## Approvals still apply

This skill decides who does the work, not whether it may start. Follow "Workflow", "Ask first" and "Branches" in `AGENTS.md`:

- Small change: describe the design in chat and wait for approval before dispatching a writer. Large change: approved spec, then approved plan.
- Nobody commits unless the user asked for it or approved a plan with per-task commits. Nobody pushes, merges or opens a PR unless asked.
- Delegation does not widen scope or grant permission for external actions.

## Root responsibilities

The root owns:

- understanding the request and acceptance criteria
- architecture, decomposition and task routing
- integrating results, reviewing changes and final acceptance
- the final response to the user

The root must not edit, read or search application source, implement fixes, or run builds, tests or linters. Delegate those tasks. It may use `git status`, `git log`, `git diff` and `git show` to review changes. Being able to do the work yourself is not a reason to.

**Only `haiku-xhigh` explores source.** Every other subagent dispatches `haiku-xhigh` itself to find, search or explore, then Reads only the files Haiku named or its brief lists. A writer must Read a file before Edit accepts it, and a reviewer Reads the files in its diff.

`haiku-xhigh` searches with `rg`, which skips gitignored and hidden paths. A brief that needs `.claude/` or dotfiles must say `--hidden`; one that needs `node_modules/`, such as the Next.js guides in `fe/node_modules/next/dist/docs/`, must say `--no-ignore` and name that directory. The report states the flags used.

### What the hooks enforce

`scripts/hook.py` in this skill is registered in `.claude/settings.json` and is active from the start of every session.

| Rule | Applies to |
| --- | --- |
| No Read, Grep, Glob, Edit, Write or NotebookEdit in application source, and no Grep or Glob without a path | Root |
| No shell file readers (`cat`, `head`, `sed`) on application source | Root |
| No build, test or lint commands (`make check`, `npm test`, `uv run pytest`, `uv run ruff` and similar) | Root |
| Only the three tier types, each with its matching `model`. `fork` and `web-fetch` may omit it | Root |
| No search or listing that reaches application source, by tool or by shell (`rg`, `grep`, `find`, `ls`, `git grep`, `git ls-files`) | Everyone but `haiku-xhigh` |
| No `model: "haiku"` on any other agent type | Everyone |
| No `SendMessage` to an agent idle for more than one hour | Everyone |

The hooks do not catch every route, for example a script that opens a file or a shell redirect that writes one. Do not use such a route. A denied call is an instruction to delegate, not an obstacle.

## Choose an agent

Set both `subagent_type` and the matching `model` on every dispatch. The call has no effort parameter: effort comes from the definitions in `.claude/agents/`, and the call's `model` overrides the definition's. New or edited definitions take effect only in a new session.

| `subagent_type` | `model` | Use for |
| --- | --- | --- |
| `haiku-xhigh` | `haiku` | Locate files or symbols, list a directory, read named files and report their contents, trace a call path over a few hops with clear ownership, run named gate commands and report pass or fail, answer a yes/no check against a known source. Never writes source. |
| `sonnet-high` | `sonnet` | Implement a design the root decided, in about 10 files or fewer outside the Opus-only areas: a screen, form, dialog or feature slice with an accepted prototype, a fix round with a stated fix. Also unit, integration and E2E tests, reproducing a failure, a lookup in a known authoritative source, reviewing one task's diff, and a `haiku-xhigh` task that came back short. |
| `opus-medium` | `opus` | The UI prototype, a change over about 10 files that cannot be split or that couples several layers, root-cause debugging, multi-hop traces with ambiguous ownership, conflicting sources, every change in an Opus-only area, the final review of a wave or branch, and a `sonnet-high` task that failed or needed judgment. |

**Opus-only areas in this repository, however small the change:**

- sign-in, sessions and account commands, in both parts (`fe/src/lib/session.ts`, `fe/src/lib/api/server.ts` and `fe/src/proxy.ts` included)
- the database schema and `be/migrations/`
- everything in `be/app/services/`, which reads and writes users' data
- anything that could let AI output overwrite notes or other learner choices
- the AI pipeline's handling of quota, sources and untrusted web content (`be/app/worker/`, once it exists)

Choose by size first, then by judgment. Before using Opus because of size, try to split the work by layer into tasks of about 10 files or fewer against a fixed contract. Work stays on Sonnet only while the brief leaves no real design choice. When unsure between `haiku-xhigh` and `sonnet-high`, take the higher one: a redo costs more than the effort saved.

### Escalate one way

End every Haiku and Sonnet brief with a stop condition: if the question needs judgment, the sources conflict, or the work exceeds the stated scope, stop and report the partial findings with the reason. The root redispatches with those findings pasted in, so no discovery is repeated.

- A `haiku-xhigh` task that came back incomplete is retried on `sonnet-high`.
- A task that stopped because it needed judgment, or any `sonnet-high` task that failed, is retried on `opus-medium`.
- An `opus-medium` task that fails is narrowed and retried once on a fresh agent, then reported as blocked.

If a tier's model is unavailable, report the task as blocked. Do not substitute another model or do the work as the root.

### Run and continue agents

- Agents run in the background by default. Dispatch, then keep working: design the next wave or review the previous one. Pass `run_in_background: false` only when the very next step depends on that single result. Never predict a result that has not arrived.
- For a small fix round on the same write set, continue the original writer with `SendMessage`. Start a fresh writer, with the review findings pasted in, when the first run was long or went off course.
- Never continue an agent that has been idle for more than one hour. Its prompt cache has expired, so dispatch a fresh one with the earlier findings in its brief.

## UI prototype gate

A UI feature is a new page, screen, form, table, dialog, layout, visual state or interaction. Before implementing one, dispatch one `opus-medium` agent to create exactly one browser-openable file, `docs/design/<feature>/code.html`, with its CSS and JavaScript inside. It does not edit application source. Reuse the file when an accepted one exists.

Backend, data and documentation work skips this gate, and so does a small change to an existing screen that adds no layout or state.

- **Design tokens:** the source of truth is the `@theme` block in `fe/src/app/globals.css`. Browsers do not understand `@theme`, so the prototype copies the tokens it needs, with the same names and values, into one `:root` block. Outside that block it contains no colour literals: no hex, `rgb()`, `hsl()` or `oklch()`. A missing token goes in the handoff as a proposal.
- **Text:** Vietnamese, using the exact copy from the spec.
- **Handoff:** the file path, the states shown, and any unresolved assumptions.
- **Acceptance:** the root checks the prototype against the spec and the token rule, then the user accepts it. No UI writer starts before that.

The accepted prototype is the binding visual reference. Every later UI brief (writer, fix round, test writer, reviewer) carries its path, and the agent opens it before writing or judging UI.

## Roles

| Role | Agent | Does | Returns |
| --- | --- | --- | --- |
| Explorer | `haiku-xhigh`; `opus-medium` when the trace needs judgment | Discovery, call paths, impact checks. Never edits | Paths, symbols, `path:line`, risks |
| Writer | `sonnet-high`; `opus-medium` for big work and Opus-only areas | Implements the brief, runs typecheck and lint, leaves changes uncommitted, writes no tests | Changed files, diff summary, validation, assumptions, blockers |
| Test writer | `sonnet-high` | Writes the cases in slot 6, runs only the related tests, then commits implementation and tests together if commits are authorized | Commands, outcomes, failure evidence |
| Gate runner | `haiku-xhigh` | Runs named commands | Exact command, exit status, summary lines |
| Researcher | `sonnet-high`; `opus-medium` when sources conflict or need weighing | Looks up official docs, a package's README or a file in `docs/` | Finding, source, caveats |
| Reviewer | `sonnet-high` for one task; `opus-medium` for Opus-only areas and the final review | Checks the diff against the brief and spec. Never edits | Findings by severity with `path:line` |

- A writer that finds an open decision stops and reports it. The root decides and redispatches.
- A test that fails because of the implementation is reported, not worked around. The root sends the fix to the writer, or to an `opus-medium` debugger when the cause is unclear.
- Give test writers and gate runners the known failures, or say there are none, so they can tell a regression from noise.

## Plan a wave

Before the first dispatch of a wave, write a task table. A single read-only lookup does not need one.

| id | role | agent type | write set (paths) | read set | depends on | budget |
| --- | --- | --- | --- | --- | --- | --- |

`budget` is the task's ceiling, for example `6 files / 60 calls / 45 min`. It goes into slot 9 unchanged.

- **Contracts first.** Put the shared surface (schema, validation, service signatures, API contract, error codes) in one small first task, so later writers code against a fixed contract.
- **Split by write set, not by topic.** Overlapping paths mean one task, not two.
- **Right-size.** Merge tasks smaller than the cost of loading an agent's context. Keep a writer to about 10 files, 80 tool calls and 60 minutes, because every request re-reads everything before it. Split larger work by layer: schema and services, then API endpoints, then frontend components and pages.
- **Fan out read-only work.** Dispatch all explorers, researchers and reviewers of a wave in one message.
- **One writer at a time in one checkout.** Meanwhile, explore for the next wave or review the previous one. Use one git worktree per writer only for three or more substantial, disjoint tasks; the root integrates the branches.
- **One test or build command at a time, across all worktrees.** Integration and E2E tests share their databases and ports.

## Brief a coding subagent

**The root designs; the writer implements.** Anything the writer has to invent is a decision made outside the root's review. Fill every slot. A slot you cannot fill means more design is needed before dispatching.

When the work has a tracking ID, start every dispatch prompt, read-only ones included, with `Tracking ID: <id>#<step>` on its own line, for example `sign-in#task-3`. It is how the `project-status` skill tells the tokens of parallel tasks apart. Agents that a subagent dispatches inherit it.

1. **Goal and acceptance.** The user-visible outcome and the checks that prove it, including the acceptance criteria from the spec.
2. **The design, decided.** Exact files to create and modify; every exported signature; for the frontend, what runs on the server and what is a client component; data flow; the error codes and what the user sees for each. For UI, add a **Prototype** line: its path, the states this task must reproduce, and any ruling that overrides it. Where the prototype and the brief disagree, the writer stops and reports.
3. **Context pack.** Findings already collected: existing symbols with `path:line`, contracts, fixtures, and the relevant Next.js guide. Name one sibling file as the style exemplar.
4. **Business rules, verbatim.** Quote the rule with its ID and source (`BR-02`, `NFR-05`), plus exact UI copy, validation and limits. Never paraphrase.
5. **Constraints this task can violate.** Pick from the mandatory rules in `AGENTS.md`, for example the user's ID as a required parameter, the session check in each page and endpoint, and the same "not found" result for missing data and someone else's data.
6. **Tests to write.** Name each case and what it asserts. Every new feature has a cross-account test. This slot goes to the test writer's brief, not the writer's.
7. **Out of scope.** Files and behavior not to touch. If commits are authorized, give the commit pathspec: `git commit -m "..." -- <paths>`, never a bare `git commit`, because the user may have unrelated staged work.
8. **Handoff.** Changed files, a concise diff summary, validation output, assumptions and blockers.
9. **Budget and token economy.** Paste this block with the budget filled in:

   ```text
   Budget: <N> files written, about <N> tool calls, about <N> minutes.
   - To find, search or explore source, dispatch a haiku-xhigh subagent (subagent_type "haiku-xhigh", model "haiku"); Read only files this brief lists or Haiku reports.
   - This brief is self-contained. Do not read plans, specs or other briefs. If something you need is missing, report it as a blocker. Exception: open the prototype named in the Prototype line before writing or reviewing UI.
   - Read large files with offset and limit around the lines you need.
   - In `be/`, run Python tools through `uv run`. In `fe/`, use Node 24: start each npm or npx command with `source ~/.nvm/nvm.sh && nvm use >/dev/null &&`.
   - Keep check output short without losing the exit status: `set -o pipefail; <command> 2>&1 | tail -n 25`.
   - Do not re-run a check that already passed unless you changed code since.
   - If a contract, business rule or design point is missing or contradictory, stop and report it instead of choosing.
   - When you reach the budget, stop. Report what is done, what is left and why.
   ```

A guessed rule about account isolation, learner notes or AI sources is a defect, not a detail. When a review finds that the writer chose badly, fix the slot that left the choice open before dispatching the fix.

For a read-only task, give the exact question, the scope and the expected handoff.

## Workflow

1. Identify the requested outcome. Take the acceptance criteria from the approved plan and its spec, or define them.
2. Check which approvals are needed and whether the request has a UI surface. If it is a UI feature, pass the prototype gate first.
3. Dispatch `haiku-xhigh` to collect what the design and the briefs need.
4. Split the work into bounded tasks and write the task table.
5. Dispatch the writer, then a separate test writer.
6. Review the diff and evidence against the acceptance criteria and the prototype. Send fixes back. After two fix rounds, report to the user instead of starting a third.
7. Dispatch `opus-medium` for the final review, and send serious findings through step 6.
8. Dispatch `haiku-xhigh` to run the final check from `AGENTS.md` once, on the final code. Docker must be running; if it is not, report that instead of skipping tests.
9. Report what passed, what failed or was skipped, and any remaining risk.

A check counts as passing only when a subagent reported its exact command, exit status and output summary for the current code. Tick a plan's checkbox only after that.

## Other skills

- Keep using `brainstorming` and `writing-plans` for specs and plans, then execute the plan with this skill.
- Do not use `subagent-driven-development` or `executing-plans` for source work. They assign roles, writers and tests differently.
- Tests come from the separate test writer, so the test-first order in `test-driven-development` does not bind the writer. For a bug, dispatch the failing reproduction test before the fix.
- When a skill asks for a `general-purpose` agent, use `opus-medium` for a review and `sonnet-high` for anything else.

## Context efficiency

A brief is as long as its slots require. What returns stays concise: paths, symbols, decisions and validation results. Do not request full files or logs when an excerpt is enough, and never ask an agent to repeat exploration that another agent has already reported.

## Change the hooks

When a source directory is added, update `SOURCE_PREFIXES` in `scripts/hook.py`, this file, `AGENTS.md` and the agent definitions together. Then run the hook tests, which the root may do itself:

`python3 -B -m unittest discover -s .claude/skills/fable-opus-orchestrator/scripts`
