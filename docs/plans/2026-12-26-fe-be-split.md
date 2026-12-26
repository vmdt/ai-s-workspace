# Frontend and Backend Split Implementation Plan

**Tracking ID:** fe-be-split

> **For agentic workers:** execute this plan with the `fable-opus-orchestrator` skill. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The same app, split into a Next.js frontend in `fe/` and a Python backend in `be/`, with no visible change for learners.

**Architecture:** The backend owns the database, sign-in and all rules behind `/api/*`. The frontend renders pages by calling it with the learner's session cookie, and `proxy.ts` forwards browser calls. `be/openapi.json` is the only shared contract.

**Tech Stack:** Next.js 16, TypeScript, Node 24; Python 3.14, FastAPI, SQLAlchemy 2, Alembic, Postgres 18; Pytest, Vitest, Playwright.

**Spec:** [docs/specs/2026-12-26-fe-be-split.md](../specs/2026-12-26-fe-be-split.md). Sign-in rules: [docs/specs/2026-12-26-sign-in.md](../specs/2026-12-26-sign-in.md), section 5. Isolation rules: [docs/specs/2026-12-26-architecture.md](../specs/2026-12-26-architecture.md), section 5.

**Status:** approved and completed 2026-12-26. Not integrated yet.

## Global Constraints

- Install only the packages in section 8 of the split spec, pinned to those exact versions. Transitive packages are locked in `be/uv.lock` and `fe/package-lock.json`.
- UI copy, pages and behavior do not change. Visible text exists only in `fe/`.
- The titles, steps and expected text of the 24 browser tests do not change.
- Every service function that touches a user's data takes `db`, then `user_id`. The API takes `user_id` only from the session.
- Every service function ends its transaction before it returns, reads included. Found in the Task 3 review: otherwise about 55 parallel requests stall the backend.
- Never print, log or commit the content of `.env`. Database errors must not log query values (`hide_parameters=True`).
- Leave the existing change in `.mcp.json` out of every commit.
- One commit per task on `refactor/fe-be-split`, using explicit paths and the attribution line the session requires. No push, no merge.

## Findings from a throwaway trial

Checked on 2026-12-26 with the exact versions, using a production build.

1. `proxy.ts` reads `API_URL` when a request arrives. Status codes, bodies and several `Set-Cookie` headers pass through unchanged, and so do `Origin` and `X-Real-IP`. `Host` becomes the backend's own, so the origin check must compare with `APP_URL`.
2. **`uvicorn` trusts `X-Forwarded-For` by default**, and a client can send it. Start it with `proxy_headers=False` and read only `X-Real-IP`.
3. **Code after `yield` in a FastAPI dependency runs after the response is sent.** A commit there could fail after the user was told it worked. Services commit themselves.
4. **FastAPI's slash redirect exposes the internal address.** Set `redirect_slashes=False`.
5. When the backend is down, the browser gets a plain-text 500, not JSON. The sign-in form must cope with that.
6. Next.js cuts request bodies off at 10 MB and gives up after 30 seconds. No current endpoint comes near either limit.
7. `next dev` writes its `AGENTS.md` block next to `package.json`, so it belongs in `fe/AGENTS.md`.
8. The `email-validator` package refuses `.test` addresses, which our samples use. Validate the format with a regular expression instead.

## Review Focus

Inputs the specs imply but do not spell out. Each has a test in the task named.

- Six sign-in attempts at the same moment: at most five are checked (Task 3).
- A client sends its own `X-Forwarded-For` to get around the limit (Task 3).
- A session cookie that is empty, very long or not ASCII is treated as signed out, not as a server error (Task 3).
- A keyword ID in another UUID spelling, such as with braces or without hyphens, is "not found" (Task 4).
- The backend is down while someone signs in or opens the library: they see the Vietnamese messages (Task 5).

## File Structure

| Path | Job |
| --- | --- |
| `be/app/main.py` | `create_app(settings)`: routes, middleware, error handlers |
| `be/app/__main__.py` | Starts the server, or exits naming a missing variable |
| `be/app/core/config.py`, `core/security.py` | Settings; passwords and tokens |
| `be/app/db/session.py`, `db/models.py` | Engine and sessions; tables |
| `be/app/services/{accounts,sessions,rate_limit,keywords}.py` | Rules and queries |
| `be/app/api/{deps,errors,origin,auth,keywords,health}.py` | HTTP layer |
| `be/app/cli/{__main__,accounts,seed,openapi}.py` | Commands |
| `be/tests/support/{database,e2e}.py` | Test databases; data for browser tests |
| `fe/src/proxy.ts` | Forwards `/api/*` |
| `fe/src/lib/api/{schema.d.ts,server.ts,browser.ts}` | Generated types; the two API clients |
| `fe/src/lib/{session,keywords,env}.ts` | `getCurrentUser`, `requireUser`; keyword reads; configuration |
| `Makefile` | Shared commands |

| Task | Depends on | Agent |
| --- | --- | --- |
| 1. Move the app to `fe/` | | `sonnet-high`; root edits hooks and docs |
| 2. Backend foundation | 1 | `opus-medium` |
| 3. Sign-in in the backend | 2 | `opus-medium` |
| 4. Keywords and commands | 3 | `opus-medium` |
| 5. Switch the frontend over | 4 | `opus-medium`, then `sonnet-high` for browser tests |
| 6. Shared commands and instructions | 5 | root, `sonnet-high` for the contract check |
| 7. Final review and check | 6 | `opus-medium`, `haiku-xhigh` |

Tasks run one after another, because each relies on the previous one's code. After Tasks 2 to 5, a separate `sonnet-high` agent writes the tests listed.

---

### Task 1: Move the app to `fe/`

A pure move. The app still uses its TypeScript backend, so every existing test must still pass.

**Files:**
- Move to `fe/`: `src/`, `scripts/`, `drizzle/`, `tests/`, `package.json`, `package-lock.json`, `tsconfig.json`, `next.config.ts`, `eslint.config.mjs`, `drizzle.config.ts`, `vitest.config.mts`, `playwright.config.ts`, `.env.example`. The local `.env` stays at the root: moving it was not permitted, and the new backend does not use it
- Stay at the root: `compose.yaml`, `.nvmrc`, `.gitignore`, `docs/`, `.claude/`, `AGENTS.md`, `CLAUDE.md`
- Create: `fe/AGENTS.md` (the two Next.js blocks from the root file), `fe/CLAUDE.md` (`@AGENTS.md`)
- Modify: `fe/package.json` (`db:up` uses `docker compose -f ../compose.yaml`), `.gitignore`, `AGENTS.md`, the orchestrator `SKILL.md`, `hook.py`, `test_hook.py`, `.claude/agents/*.md`

- [x] **Step 1:** Commit the approved specs and this plan: `docs: plan the frontend and backend split`.
- [x] **Step 2:** Root changes the hook tests first: `fe/` and `be/` are the source directories; `docs/`, `Makefile` and `compose.yaml` are not. Run `python3 -B -m unittest discover -s .claude/skills/fable-opus-orchestrator/scripts`. Expected: failures about `fe` and `be`.
- [x] **Step 3:** Set `SOURCE_PREFIXES = (("fe",), ("be",))`. Add `make check…`, `uv run … pytest|ruff|mypy` and `openapi-typescript` to the blocked gate commands. Update the skill, agents and `AGENTS.md` to the new directories. Run the hook tests again. Expected: OK.
- [x] **Step 4:** Move the files with `git mv`, delete the old root `node_modules/`, `.next/`, `test-results/`, `next-env.d.ts` and `tsconfig.tsbuildinfo`, and run `npm ci` in `fe/`.
- [x] **Step 5:** Run `npm run check` in `fe/`. Expected: 64 Vitest and 24 Playwright tests pass, and `git status` shows no new generated file.
- [x] **Step 6:** Commit: `refactor: move the Next.js app to fe`.

---

### Task 2: Backend foundation

**Files:**
- Create: `be/pyproject.toml`, `be/uv.lock`, `be/.python-version`, `be/.env.example`, `be/alembic.ini`, `be/migrations/env.py`, `be/migrations/versions/0001_initial.py`, `be/app/main.py`, `be/app/__main__.py`, `be/app/core/config.py`, `be/app/db/{session,models}.py`, `be/app/api/{deps,errors,origin,health}.py`
- Test: `be/tests/conftest.py`, `be/tests/support/database.py`, `be/tests/unit/test_config.py`, `be/tests/integration/{test_schema,test_app}.py`

**Interfaces (produces):**
- `Settings(database_url: str, app_url: str)`, `load_settings() -> Settings`, `ConfigError`. `postgres://` and `postgresql://` addresses are both accepted. `app_url` is reduced to its origin.
- `create_app(settings: Settings) -> FastAPI`. It opens no database connection until a request needs one.
- `python -m app [--host 127.0.0.1] [--port 8000] [--reload]`
- Models `User`, `UserSession`, `RateLimit`, `Keyword` with the columns, constraints and index in sign-in spec section 7. `keyword.text` keeps the check `text ~ '\S'`.
- `ApiError(status: int, code: str, field: str | None = None)`, and `DbSession`, a FastAPI dependency type that yields a session and never commits.
- Test helpers: `prepare_database(url)` creates and migrates a database, and refuses any name except `ai_study_test` and `ai_study_e2e`. Fixtures: `db`, `client` (sends the right `Origin`).

**Decisions:** Ruff rule `TID251` bans `sqlalchemy`, `psycopg` and `app.db.models` in `app/api/`; `app/db/session.py` re-exports the `Session` type. Mypy runs in strict mode. The OpenAPI page and `/docs` are off.

- [x] **Step 1:** Create the project with `uv` and Python 3.14, install the packages, and write the code above.
- [x] **Step 2:** Tests:
  - `test_config`: valid values load; each variable, missing or empty, is named and no value is shown; a non-Postgres address is refused; `app_url` loses its path and trailing slash.
  - `test_schema`: migrations run on an empty database and the models match them (`alembic check`); a keyword of only whitespace is refused; deleting a user deletes their sessions and keywords.
  - `test_app`: health returns 200, or 503 `UNAVAILABLE` when the database is unreachable; an unknown path returns 404 `NOT_FOUND` in the standard shape; an unexpected error returns 500 `INTERNAL` without details, and the log has no query values; a POST with a missing or foreign `Origin` returns 403 `FORBIDDEN_ORIGIN`; `/api/health/` does not redirect.
  - Start `python -m app` without `DATABASE_URL`. Expected: exit code 1 and one line naming it.
- [x] **Step 3:** In `be/`: `uv run ruff check . && uv run ruff format --check . && uv run mypy . && uv run pytest`. Expected: all pass. Add a temporary `import sqlalchemy` to `app/api/health.py`. Expected: Ruff reports `TID251`. Remove it.
- [x] **Step 4:** Commit: `feat: add the Python backend foundation`.

---

### Task 3: Sign-in in the backend

**Files:**
- Create: `be/app/core/security.py`, `be/app/services/{accounts,sessions,rate_limit}.py`, `be/app/api/auth.py`
- Modify: `be/app/api/deps.py`, `be/app/main.py`
- Test: `be/tests/unit/test_security.py`, `be/tests/integration/{test_accounts,test_auth}.py`

**Interfaces (produces):**
- `security`: `hash_password(password) -> str`, `verify_password(password_hash: str | None, password) -> bool` (always computes a hash, also for `None`), `generate_password() -> str`, `new_token() -> str`, `hash_token(token) -> str`
- `accounts`: `create_account(db, email, name) -> CreatedAccount(user_id, password)`, `reset_password(db, email) -> str`, `authenticate(db, email, password) -> VerifiedUser | None`, `AccountError` with the four English messages used today
- `sessions`: `create_session(db, verified) -> str | None` (nothing if the password changed since it was checked), `find_user(db, token) -> SignedInUser | None`, `renew_session(db, token) -> bool`, `delete_session(db, token) -> None`
- `rate_limit`: `allow_attempt(db, key, limit=5, window=timedelta(minutes=1)) -> bool`, one atomic upsert, committed before the password is checked
- `CurrentUser`, a FastAPI dependency type, or 401 `UNAUTHENTICATED`
- The four `/api/auth/*` endpoints in split spec section 5

**Order in `POST /api/auth/sign-in`:** origin, input format, attempt limit, password, new session. A malformed request guesses nothing, so it does not count as an attempt.

- [x] **Step 1:** Write the code. Follow sign-in spec section 5, rules 1, 2 and 4 to 12.
- [x] **Step 2:** Tests in `test_security`: generated passwords have 20 letters and digits and differ; a token's hash is not the token; a password over 128 characters is refused without hashing.
- [x] **Step 3:** Tests in `test_accounts`: every case of `accounts.test.ts`.
- [x] **Step 4:** Tests in `test_auth`:
  - the correct password opens a session, and the cookie has exactly the attributes in rule 9, with `Secure` only for an HTTPS address
  - a wrong password and an unknown email give the same response, and both run a password check
  - no endpoint creates an account
  - the 6th attempt in a minute gets 429 and another IP address does not; six at once let at most five through; changing `X-Forwarded-For` does not help; a refused attempt does not extend the minute
  - the database holds only the token's hash, and that hash does not work as a cookie
  - `renew` extends a session last renewed over 1 day ago and sets the cookie; `me` never changes the expiry
  - an expired, deleted, empty, very long or non-ASCII cookie gets 401
  - sign-out deletes only this session and also succeeds without one
  - signing in deletes the user's expired sessions
- [x] **Step 5:** Run the backend checks from Task 2, Step 3. Expected: all pass.
- [x] **Step 6:** An `opus-medium` agent that did not write the code reviews it against sign-in spec section 5. Fix every serious finding, with a failing test first.
- [x] **Step 7:** Commit: `feat: add sign-in to the backend`.

---

### Task 4: Keywords and commands

**Files:**
- Create: `be/app/services/keywords.py`, `be/app/api/keywords.py`, `be/app/cli/{__main__,accounts,seed,openapi}.py`, `be/openapi.json`, `be/tests/support/e2e.py`
- Test: `be/tests/integration/{test_keywords,test_cli}.py`

**Interfaces (produces):**
- `list_keywords(db, user_id) -> list[Keyword]`, ordered by `created_at`, then `id`, both descending
- `get_keyword(db, user_id, keyword_id: str) -> Keyword | None`. Only the standard lowercase or uppercase UUID spelling counts as well formed.
- `GET /api/keywords` and `GET /api/keywords/{id}`
- `python -m app.cli user-create | user-reset-password | seed | export-openapi [--check]`. Output text matches today's, except that usage lines name the new commands. `export-openapi` needs no environment variables.
- `python -m tests.support.e2e prepare | create-user | age-session | break-keywords | restore-keywords`, which print JSON and refuse any database except `ai_study_e2e`

- [x] **Step 1:** Write the code. `seed` uses the same accounts and keywords as `fe/scripts/seed.ts`.
- [x] **Step 2:** Tests in `test_keywords`: every case of `keywords.test.ts`; both endpoints return 401 without a session; someone else's, unknown and malformed IDs give identical 404 responses; other UUID spellings are "not found".
- [x] **Step 3:** Tests in `test_cli`: every case of `scripts.test.ts`; `export-openapi --check` fails after a change to a response model.
- [x] **Step 4:** Run the backend checks. Expected: all pass.
- [x] **Step 5:** Commit: `feat: add keywords and account commands to the backend`.

---

### Task 5: Switch the frontend over

**Files:**
- Create: `fe/src/proxy.ts`, `fe/src/lib/api/{schema.d.ts,server.ts,browser.ts}`, `fe/src/lib/{session,keywords,env}.ts`
- Modify: `fe/src/app/sign-in/{page,sign-in-form,messages}`, `fe/src/app/library/page.tsx`, `fe/src/app/keywords/[id]/page.tsx`, `fe/src/components/{workspace-shell,session-renewal,sign-out-button}.tsx`, `fe/src/instrumentation.ts`, `fe/.env.example`, `fe/eslint.config.mjs`, `fe/package.json`, `fe/playwright.config.ts`, `fe/vitest.config.mts`
- Delete: `fe/src/server/`, `fe/src/app/api/`, `fe/src/lib/auth-client.ts`, `fe/scripts/`, `fe/drizzle/`, `fe/drizzle.config.ts`, `fe/tests/integration/`, `fe/tests/support/`
- Test: `fe/tests/unit/*`, `fe/tests/e2e/*`

**Interfaces:**
- Consumes: the API contract, and the `tests.support.e2e` commands from Task 4
- Produces: `getCurrentUser(): Promise<CurrentUser | null>` (`null` only for a 401 or when there is no session cookie, so the sign-in page still opens while the backend is down), `requireUser(returnTo): Promise<CurrentUser>`, `listKeywords(): Promise<Keyword[]>`, `getKeyword(id): Promise<Keyword | null>` (only a 404 means `null`), `signInErrorMessage({ status?, code?, field? }): string`, `parseEnv(source): { API_URL: string }`. Any other response throws, so `error.tsx` explains it.

**Decisions:** the server client sends only the `session` cookie, uses `cache: "no-store"` and stops after 10 seconds. `SessionRenewal` posts to `/api/auth/renew`. `API_URL` is read when it is needed, so a build works without it. Playwright starts the backend on 127.0.0.1:8100 and the frontend on 3100. The backend tests also empty `ai_study_e2e`, so they never run at the same time as the browser tests.

- [x] **Step 1:** Generate the types, write the code, delete the old backend and uninstall the seven packages in split spec section 8.
- [x] **Step 2:** `rg -n "better-auth|drizzle|from \"pg\"|zod" fe --glob '!package-lock.json'`. Expected: no result. In `fe/`: `npm run typecheck && npm run lint`. Expected: exit 0.
- [x] **Step 3:** Unit tests: `env` covers `API_URL`; `sign-in-messages` covers the new codes and a failure without a code; `return-path` is unchanged.
- [x] **Step 4:** Browser tests: change only setup, endpoint addresses and the cookie name. Expected: the same 24 titles, all passing.
- [x] **Step 5:** Add one browser test in the `outage` project: with the backend stopped, sign-in shows "Chưa đăng nhập được. Kiểm tra kết nối rồi thử lại." and the library shows "Chưa tải được trang này." Use a second frontend on port 3101 that points at an unused port.
- [x] **Step 6:** Compare `git diff` for `fe/tests/e2e/` with the constraint on titles, steps and expected text.
- [x] **Step 7:** Commit: `refactor: use the Python backend from the frontend`.

---

### Task 6: Shared commands and instructions

**Files:**
- Create: `Makefile`
- Modify: `AGENTS.md`, `.gitignore`, `compose.yaml` if needed, the orchestrator `SKILL.md`, `.claude/agents/*.md`, the status line of `docs/plans/2026-12-26-sign-in.md`

- [x] **Step 1:** Write the `Makefile` with the targets in split spec section 7. It must work with GNU Make 3.81 and pick Node 24 itself. `make setup` creates a missing `.env` from its example and never overwrites one. `make check` stops at the first failure and runs the contract check through `export-openapi --check` and `openapi-typescript --check`.
- [x] **Step 2:** Create the local `fe/.env` and `be/.env` from their examples. Leave the old root `.env` for the project owner to delete.
- [x] **Step 3:** Update `AGENTS.md`: commands, architecture, and the rules on database access, `user_id` and session checks. Name sign-in, `be/app/services/` and `be/migrations/` as the Opus-only areas in the skill.
- [x] **Step 4:** Mark the old sign-in plan as replaced by this one for everything server-side.
- [x] **Step 5:** Change a response model. Expected: `make check` fails at the contract check. Undo it.
- [x] **Step 6:** Run `make db && make seed && make dev`, then sign in with a printed account at http://localhost:3000 and open a keyword. Stop the servers. Expected: it works, and `git status` shows no generated file.
- [x] **Step 7:** Commit: `chore: add shared commands and update the instructions`.

---

### Task 7: Final review and check

- [x] **Step 1:** A fresh `opus-medium` agent reviews `git diff feat/phase-1-capture-library...HEAD` against the three specs and the Review Focus list.
- [x] **Step 2:** Fix every serious finding, with a failing test first. After two rounds, report instead of starting a third.
- Found on 2026-12-26: no Critical. Important: no test pinned the 7-day lifetime a session gets at sign-in; API answers had no `Cache-Control`. Both are fixed in Step 2, along with tests for the renewal threshold and the 10-second limit.
- Left for later: a `statement_timeout` for queries, and the "system interrupted" page a learner sees when the session ends within the few milliseconds between two calls of one page.
- [x] **Step 3:** `make check` on the final code. Expected: exit code 0, with at least 25 browser tests.
- [x] **Step 4:** Tick the boxes, set the status, commit, and ask the project owner how to integrate the branch.

## Not covered here

Deployment. Before the first one, decide whether the session cookie gets the `__Host-` prefix, which matters if the app shares a domain with other sites. Also confirm that the backend is unreachable from outside, and that the host always sets `X-Real-IP` and overwrites a value sent by a client.
