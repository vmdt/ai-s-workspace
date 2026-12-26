# Split into a Next.js frontend and a Python backend

**Tracking ID:** fe-be-split

Date: 2026-12-26. Status: approved 2026-12-26.
Shared architecture: [2026-12-26-architecture.md](2026-12-26-architecture.md). Sign-in behavior: [2026-12-26-sign-in.md](2026-12-26-sign-in.md).

## 1. Purpose

Move from one TypeScript codebase to two separate parts: `fe/` (Next.js) and `be/` (Python). The backend owns the database, sign-in, business rules and, later, the AI jobs. The frontend only shows the UI.

The project owner asked for this on 2026-12-26. Only one story is finished and nothing is deployed, so the change is cheap now and gets more expensive with every story.

**It has succeeded if** a learner notices no difference from today, `fe/` contains no database access, and `be/` contains no UI text.

**It has failed if** any sign-in or data isolation rule becomes weaker.

## 2. Scope

**Included**

- Move the Next.js app to `fe/`, with the same pages, copy and behavior.
- Rebuild in Python what is now in `src/server/`, `scripts/` and `drizzle/`.
- Replace Better Auth with sign-in code in `be/`.
- One set of commands at the root to install, run and check both parts.
- Update `AGENTS.md`, the orchestrator skill, its agents and its hooks to the new directories and commands.

**Not included**

- New features or UI changes.
- The AI worker, its queue and any AI dependency. US-ENR-01 adds them.
- Deployment.
- Keeping existing data. Only sample data exists, so the local databases are recreated.

## 3. Approaches considered

| Approach | Gains | Costs |
| --- | --- | --- |
| **A. Python owns the whole backend (chosen)** | One clear boundary. One place enforces data isolation | Sign-in and the data layer are rewritten |
| B. Next.js keeps sign-in and data, Python runs only AI jobs | Smallest change | Two languages share one database, so rules live in two places |
| C. Like A, but the browser calls Python directly | Next.js does less | Needs CORS and cross-site cookies, which are easy to get wrong |

The project owner chose A.

## 4. Target layout

```
fe/
  src/app/          pages and routes
  src/components/   shared UI
  src/lib/          API client, generated API types, helpers
  src/proxy.ts      forwards /api/* to the backend
  tests/unit/  tests/e2e/
be/
  app/api/          HTTP routes, request and response models, error mapping
  app/services/     business rules and all queries on user data
  app/db/           engine, session, table models
  app/core/         configuration, passwords, tokens
  app/cli/          account commands, sample data, OpenAPI export
  app/worker/       AI jobs; does not exist until US-ENR-01
  migrations/       Alembic
  tests/unit/  tests/integration/  tests/support/
docs/  compose.yaml  Makefile  AGENTS.md
```

`fe/` and `be/` never import from each other. Their only shared contract is `be/openapi.json`.

## 5. The API contract

- `be/openapi.json` is exported from the backend. `fe/src/lib/api/schema.d.ts` is generated from it. Both are committed, and the final check fails when either is out of date.
- Field names are in snake_case. Times are ISO 8601 with a time zone.
- An error always has the same shape, `{"error": {"code": "INVALID_INPUT", "field": "email"}}`, where `field` may be `null`. It has no text for the user: all UI copy is in `fe/`.

| Endpoint | Success | Errors |
| --- | --- | --- |
| `POST /api/auth/sign-in` with `email`, `password` | 200 with the user, and sets the cookie | 401 `INVALID_CREDENTIALS`, 422 `INVALID_INPUT`, 429 `RATE_LIMITED` |
| `POST /api/auth/sign-out` | 204, and clears the cookie, also without a session | |
| `POST /api/auth/renew` | 204, and sets the cookie again | 401 `UNAUTHENTICATED` |
| `GET /api/auth/me` | 200 with `id`, `name`, `email`. Never renews the session | 401 `UNAUTHENTICATED` |
| `GET /api/keywords` | 200 with `items`, each with `id`, `text`, `created_at`, newest first | 401 `UNAUTHENTICATED` |
| `GET /api/keywords/{id}` | 200 with the keyword | 401 `UNAUTHENTICATED`, 404 `NOT_FOUND` |
| `GET /api/health` | 200 when the database answers | 503 `UNAVAILABLE` |

Any request that changes something also gets 403 `FORBIDDEN_ORIGIN` when its origin is wrong. A body over 1 MB gets 413 `BODY_TOO_LARGE`. An unexpected failure is 500 `INTERNAL`, without details. Every answer carries `Cache-Control: no-store`, errors included.

## 6. How the parts talk

- **The browser** only calls the frontend's own address. `proxy.ts` forwards `/api/*` to `API_URL`. This is not done in `next.config.ts`, because Next.js fixes those addresses at build time.
- **Server-rendered pages** call the backend directly and pass on only the session cookie. A call is abandoned after 10 seconds.
- **`proxy.ts` makes no access decisions.** The backend checks the session on every request.
- **The backend is private.** Only the frontend can reach it. Locally it listens on `127.0.0.1`. Next.js shows its internal address in a response header, so its safety must come from the private network, not from a secret address.
- **The IP address** for the attempt limit comes only from `X-Real-IP`. The backend ignores `X-Forwarded-For`, which a client can fill in freely.

| Part | Variables |
| --- | --- |
| `fe/` | `API_URL` |
| `be/` | `DATABASE_URL`, `APP_URL` (the address users open) |

If one is missing or invalid, that part stops at startup and names it without showing its value. `BETTER_AUTH_SECRET` disappears: session tokens are random and need no signing key. Each part has its own `.env.example`.

## 7. Commands

Run from the root:

| Command | Does |
| --- | --- |
| `make setup` | Installs both parts and the test browser |
| `make db` | Starts Postgres and applies migrations |
| `make dev` | Runs both parts |
| `make seed` | Recreates the sample accounts and prints their passwords |
| `make api-types` | Exports `openapi.json` and regenerates the frontend types |
| `make check` | Type checks, lint, contract check and all tests of both parts |

Account commands run in `be/`: `uv run python -m app.cli user-create` and `user-reset-password`, with the same arguments and output as today.

## 8. Dependencies

`AGENTS.md` requires approval for these. Approving this spec approves them. Versions were checked on 2026-12-26 and are pinned exactly.

| Part | Added | Removed |
| --- | --- | --- |
| `be/`, to run | Python 3.14, `fastapi` 0.168.5, `uvicorn` 0.58.0, `sqlalchemy` 2.1.10, `alembic` 1.20.1, `psycopg` 3.3.11, `pydantic-settings` 2.16.4, `argon2-cffi` 25.1.0 | |
| `be/`, for development | `pytest` 9.2.0, `httpx` 0.29.0, `ruff` 0.17.8, `mypy` 2.5.0 | |
| `fe/`, to run | `openapi-fetch` 0.17.0 | `better-auth`, `drizzle-orm`, `pg`, `zod` |
| `fe/`, for development | `openapi-typescript` 7.13.0 | `drizzle-kit`, `tsx`, `@types/pg` |

`uv` manages Python and its packages. It is already on the development machine and installs Python 3.14 itself.

## 9. Testing

- **The 24 existing browser tests are the proof that nothing changed.** They keep their titles, steps and expected text. Only their setup, endpoint addresses and cookie name may change.
- **Backend tests** cover every case of today's integration tests, plus the new sign-in code: session token storage, the origin check, simultaneous sign-in attempts and the time taken for an unknown email.
- **Test data for browser tests** comes from a command in `be/tests/support/`, which refuses any database except `ai_study_e2e`. The frontend tests never open a database connection.
- **Boundaries:** Ruff blocks database imports in `be/app/api/`. The frontend has no database driver installed.
- **Hooks:** the orchestrator hook tests pass with `fe/` and `be/` as the source directories.

## 10. Risks

| Risk | Mitigation |
| --- | --- |
| Our own sign-in code has a flaw that Better Auth would have avoided | Small scope, rules written in the sign-in spec, a test for each, separate review before merging |
| The frontend and backend disagree about the API | Generated types and the contract check |
| The backend becomes reachable from outside, so a client can fake its IP address | Private network only. Confirm this before the first deployment, along with the existing `X-Real-IP` check |
| Every page needs one more network call | Both parts run in the same region. Measure during the deployment story |

## 11. Decided by the spec author

- Synchronous database access in the backend. It is simpler, and 20 users do not need more. Every service function ends its transaction before it returns, because a request that keeps a connection while it waits can stall the whole backend.
- A `Makefile` for the shared commands, so neither part depends on the other's tools.
- The work happens on `refactor/fe-be-split`, which starts from the unmerged `feat/phase-1-capture-library`.
