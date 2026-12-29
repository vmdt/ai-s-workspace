# Instructions for AI agents

AI Study Workspace is a web app where a small invited group captures keywords, gets AI summaries with sources, and explores them as mind maps. What matters most: one account never sees another account's data, and AI never overwrites what a learner wrote.

Architecture and decisions: `docs/specs/2026-12-26-architecture.md`. Read it before designing a feature.

## Branches
- Work on a branch created from `main`. Never commit directly to `main`.
- Commit only when asked. An approved plan counts as that request for its per-task commits on the feature branch.
- Never push, merge or open a PR unless asked.

## Commands
The app has two parts, `fe/` and `be/`, which run as three processes: the frontend (Next.js, port 3000), the API (Python, port 8000) and the worker (Python), which researches keywords. Run the `make` commands from the root.

You need Node 24 (`nvm install`), `uv` and a running Docker.
- Set up once: `make setup`. It also creates a missing `fe/.env` and `be/.env` from their examples.
- Start the database and apply migrations: `make db`. If it fails because a table already exists, the database still has the tables of the old TypeScript backend: drop and recreate `ai_study`.
- Create sample accounts, printing their passwords: `make seed`
- Run everything: `make dev`, then open http://localhost:3000. To run one alone: `npm run dev` in `fe/`, or `uv run python -m app --reload` (API) or `uv run python -m app.worker` (worker) in `be/`. The worker does not reload: restart it after changing its code. It does nothing until `ENRICHMENT_ENABLED` is true in `be/.env`.
- After changing the API: `make api-types`, and commit both generated files
- Final check: `make check` (types, lint, API contract, all tests, build)

In `be/`:
- Manage accounts: `uv run python -m app.cli user-create --email <email> --name <name>`, `uv run python -m app.cli user-reset-password --email <email>`
- Compare AI models: `uv run python -m app.worker.compare --file <keywords> --models <a,b>`. It costs money and search credits, so only the project owner runs it.
- Test one file: `uv run pytest <path>`
- Create a migration: `uv run alembic revision --autogenerate -m "<message>"`, then review it

In `fe/`:
- Test one file: `npm test -- <path>`
- Test one E2E file: `npm run test:e2e -- <path>`. It starts its own servers. Do not run it at the same time as `pytest`: both use the `ai_study_e2e` database.

## Architecture
- `be/app/api/`: HTTP routes. Get data only through `be/app/services/`.
- `be/app/services/`: business rules and all queries on users' data.
- `be/app/worker/`: takes queued keywords, searches the web through an adapter, writes definitions through commandcode.ai, and saves them through `be/app/services/`. A new search service needs one adapter file and one line in `PROVIDERS` in `search.py`.
- `be/app/db/`, `be/app/core/`: tables and database sessions; configuration, passwords and tokens.
- `be/app/cli/`: account commands, sample data and the OpenAPI export.
- `be/migrations/`: Alembic migrations. Never edit one that has been committed; create a new one.
- `be/openapi.json`: the only contract between the two parts. It is generated, and so is `fe/src/lib/api/schema.d.ts`. Never edit either.
- `fe/src/app/`, `fe/src/components/`: pages and UI. Pages get data through functions in `fe/src/lib/`.
- `fe/src/proxy.ts`: forwards the browser's `/api/*` calls to the backend. It makes no access decisions.

## Mandatory rules
- Never commit secrets or real customer data.
- Only `be/` connects to the database. Inside it, `be/app/api/` never does.
- Every service function that reads or writes a user's data takes `db`, then `user_id`. The API takes `user_id` from the session, never from the request. One exception: `be/app/services/enrichment_queue.py` claims runs across accounts, and only `be/app/worker/` may import it.
- Every service function ends its transaction before it returns, reads included. Otherwise parallel requests can stall the backend.
- Every endpoint that needs sign-in declares `CurrentUser`. Every page that needs sign-in calls `requireUser` itself, before reading data. Do not rely on a layout or `proxy.ts`.
- Every domain table has a required `user_id`, and foreign keys between domain tables include it.
- Someone else's data and missing data give the same "not found" result. Every new feature has a cross-account test.
- Only the worker calls AI and web search services. Their API keys never reach `fe/` or the browser.
- UI text is in Vietnamese and exists only in `fe/`. Code, comments, specs and plans are in English.

## Ask first
- Changing an API contract.
- Adding a dependency.
- Touching authentication or customer data.

## Tests
- While coding, run only the related tests. Run the full suite once, at the final check.
- Report a check as passing only after running it and reading its output, or after a subagent reports its exact command, exit status and output summary.

## Workflow
- Question or feasibility check: answer it, and discard any trial code.
- Small change (within an existing flow): describe the design in a few sentences in chat, wait for approval, then code.
- Large change: spec, plan, code and test, review, final check, then merge or PR. Wait for approval after the spec, after the plan, and before integrating.
- Review: fix all serious findings. After two fix rounds, report back instead of starting a third.
- Specs go in `docs/specs/YYYY-MM-DD-<name>.md`, plans in `docs/plans/YYYY-MM-DD-<name>.md`. Do not use `docs/superpowers/`.
- UI prototypes are a single HTML file in `docs/design/<name>/`.
- Briefs, logs and screenshots are temporary: keep them in gitignored directories and delete them when done.

## Code review
- Before raising a PR, use the `requesting-code-review` skill. Its reviewer is `opus-medium` and also gets `REVIEW.md`.
- When a review comes back, from a person or a tool, use the `receiving-code-review` skill before changing anything. Two fix rounds at most, as above.
- Raising a PR on GitHub starts an automatic review for the team lead. `REVIEW.md` holds its rules, whichever tool runs it. Setup and switching tools: `docs/code-review.md`.
- An automatic reviewer only comments. The team lead decides and merges.
- Review feedback from any AI, including comments, summaries and replies, is written in English. The format is in `REVIEW.md`.
- Replying on GitHub or pushing fixes still needs a request from the user.

## Project tracking
Progress lives in `docs/project-status/`. Read `status.json` there to see what is in flight.

- Use the `project-status` skill when saving a spec or plan, starting, resuming or finishing implementation, or recording a blocker, and to answer questions about progress or token use. Discussion alone creates no item.
- Specs and plans carry `**Tracking ID:** <id>` under the title. Reuse it; never create a second ID for the same work.
- When work on a task starts, run `python3 .claude/skills/project-status/scripts/usage.py focus <id> --from-start`.
- Every subagent dispatch prompt for tracked work contains `Tracking ID: <id>#<step>` on its own line.
- Only the root session writes tracking data, and only through the skill's scripts. Subagents report to it.
- `done` needs a real passing `make check`. Never record a check that did not run.

## Mandatory orchestration for source work

**Claude Code:** Use the [Fable/Opus orchestrator skill](.claude/skills/fable-opus-orchestrator/SKILL.md) for any work that implements, migrates, refactors, reviews, investigates or debugs application source (`fe/`, `be/`). Invoke it on its own, before the first source search, read or edit, including when executing an approved plan. Do not run other tools in the same step. This is a standing request to use subagents for that work. It does not apply to work that touches only docs or configuration. It does not apply to an automatic PR reviewer on GitHub either, which reads source itself and follows `REVIEW.md`.

- The root (main session) keeps architecture, decomposition and acceptance. Subagents follow their brief and do not invoke this skill.
- `haiku-xhigh` (`model: haiku`): locating files, reading named files, short traces, running named gate commands. It never writes source.
- `sonnet-high` (`model: sonnet`): implementation of a decided design up to about 10 files, test writing, reproductions and per-task review.
- `opus-medium` (`model: opus`): only big or hard work, meaning changes over about 10 files that cannot be split, UI prototypes, debugging, any change to sign-in, the database schema or functions that handle user data, and final review.
- Only `haiku-xhigh` may search application source. Every other subagent dispatches `haiku-xhigh` to find, search or explore, and reads only named files.
- The root does not edit, read or search application source (including with `grep` or `rg` across the whole repository) and does not run build, test or lint commands. It works from subagent reports and git diffs.
- Hooks in `.claude/settings.json` enforce these rules from the start of every session and need `python3`. A denied call means delegate; do not bypass it with another tool or script.
- Do not continue a subagent idle for more than one hour. Dispatch a fresh agent with the earlier findings in its brief.
- If another skill conflicts on roles, parallel writers or who writes and runs tests, the orchestrator skill wins. The approval and commit rules in this file still apply.

## Skills
- If a skill conflicts with this file, follow this file. This includes where documents are saved, when to commit, and when to run the full suite.
- Skills are installed in the repo without a prefix: read `superpowers:<name>` in a skill as `<name>`.
- Do not edit the skills listed in `skills-lock.json`; put project overrides here.
