# Instructions for AI agents

AI Study Workspace is a web app where a small invited group captures keywords, gets AI summaries with sources, and explores them as mind maps. What matters most: one account never sees another account's data, and AI never overwrites what a learner wrote.

Architecture and decisions: `docs/specs/2026-12-26-architecture.md`. Read it before designing a feature.

## Branches
- Work on a branch created from `main`. Never commit directly to `main`.
- Commit only when asked. An approved plan counts as that request for its per-task commits on the feature branch.
- Never push, merge or open a PR unless asked.

## Commands
Use Node 24 (`nvm use`). Docker must be running for the database and for integration and E2E tests.
- Install: `npm ci`, then `npx playwright install chromium`
- Configure once: copy `.env.example` to `.env` and set `BETTER_AUTH_SECRET` as it explains
- Start the database: `npm run db:up`
- Apply migrations: `npm run db:migrate`
- Create sample accounts, printing their passwords: `npm run db:seed`
- Run: `npm run dev`
- Manage accounts: `npm run user:create -- --email <email> --name <name>`, `npm run user:reset-password -- --email <email>`
- Test one file: `npm test -- <path>`
- Test one E2E file: `npm run test:e2e -- <path>`
- Final check: `npm run check` (typecheck, lint, all tests, build)

## Architecture
- `src/app/`: Next.js pages and routes. Gets data only through functions in `src/server/`.
- `src/server/`: database, sign-in and domain logic. Server only; never import it from a client component.
- `src/worker/`: background AI jobs, reuses `src/server/`. Does not exist until US-ENR-01.
- `scripts/`: account commands and sample data.
- `drizzle/`: generated migrations. Never edit one that has been committed; generate a new one.

## Mandatory rules
- Never commit secrets or real customer data.
- Only `src/server/` and `scripts/` import the database.
- Every function that reads or writes a user's data takes `userId` as its first parameter. In the web app it comes from the session, never from the request.
- Every page or action that needs sign-in checks the session itself. Do not rely on a layout or `proxy.ts`.
- Every domain table has a required `user_id`, and foreign keys between domain tables include it.
- Someone else's data and missing data give the same "not found" result. Every new feature has a cross-account test.
- Only the worker calls AI and web search services. Their API keys never reach the web app or the browser.
- UI text is in Vietnamese. Code, comments, specs and plans are in English.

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

## Mandatory orchestration for source work

**Claude Code:** Use the [Fable/Opus orchestrator skill](.claude/skills/fable-opus-orchestrator/SKILL.md) for any work that implements, migrates, refactors, reviews, investigates or debugs application source (`src/`, `scripts/`, `tests/`, `drizzle/`). Invoke it on its own, before the first source search, read or edit, including when executing an approved plan. Do not run other tools in the same step. This is a standing request to use subagents for that work. It does not apply to work that touches only docs or configuration.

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

<!-- BEGIN:nextjs-agent-rules -->

## This is NOT the Next.js you know

This version has breaking changes — APIs, conventions, and file structure may all differ from your training data. Read the relevant guide in `node_modules/next/dist/docs/` (resolved from this file's directory; in monorepos the `next` package may not be visible from the repo root) before writing any code. Heed deprecation notices.

This block is written and re-added by `next dev` — verify at `node_modules/next/dist/server/lib/generate-agent-files.js`. Removing it from a diff only re-creates the uncommitted change; committing it with your work keeps the tree clean.

<!-- END:nextjs-agent-rules -->

<!-- BEGIN:nextjs-agent-upgrade -->

## Next.js upgrade reminders

Upgrade reminders emitted by this project's installed Next.js CLI during `next dev` or `next build` are part of the `experimental.agentUpgrade` workflow. Follow these reminders' instructions while respecting user instructions declining upgrades.

<!-- END:nextjs-agent-upgrade -->
