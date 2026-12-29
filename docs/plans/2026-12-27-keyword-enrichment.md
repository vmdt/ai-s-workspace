# Keyword Enrichment Implementation Plan

**Tracking ID:** keyword-enrichment

> **For agentic workers:** execute this plan with the `fable-opus-orchestrator` skill. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** After a learner saves a keyword, research starts by itself, its progress shows without a reload, and it ends in a short definition with real sources. The search service can be replaced with one adapter file and two settings.

**Architecture:** `create_keyword` saves an `enrichment_run` row in the same transaction. A separate worker process claims rows, searches through an adapter, writes through commandcode.ai, and saves the result through user-scoped services. Server components render progress; one small client component polls and refreshes the page.

**Tech Stack:** Python 3.14, FastAPI, SQLAlchemy 2.1, Alembic, Postgres 18, `anthropic`, `httpx2`; Next.js 16.5, React 19, Tailwind CSS 4, `openapi-fetch`; Pytest, Vitest, Playwright.

**Spec:** [docs/specs/2026-12-27-keyword-enrichment.md](../specs/2026-12-27-keyword-enrichment.md), approved 2026-12-27. It holds the exact UI copy (section 4), the rules (5), the adapter (6), the writer (7), the API and settings (8) and the data (9). Briefs quote them verbatim.

**Status:** plan approved by the project owner on 2026-12-27; UI prototype accepted on 2026-12-29. Tasks 1 to 7 done on 2026-12-29. Task 6 is a rework approved the same day: it replaces Anthropic's own API with commandcode.ai, and where it differs from Tasks 2 and 5, Task 6 counts. Task 7 is a second rework: it adds the Command Code CLI as a writer and makes it the default. Open for the project owner: the first real call through the CLI, and the model comparison (NFR-02).

## Global Constraints

- New dependencies: only `anthropic==2.25.0` and `httpx2==2.18.2`, in `be/`.
- UI text is Vietnamese, exists only in `fe/`, and matches spec section 4 exactly.
- Every service function takes `db`, then `user_id`, and ends its transaction on every path. The one exception is `enrichment_queue.py`, which only `be/app/worker/` may import.
- No database transaction is open while the worker waits for another service.
- Only `be/app/worker/` calls a search or AI service. No test calls a real one, and no test needs a key.
- Keys, keywords and page text never appear in a log, an error message or `repr`.
- Someone else's item, a missing item and a malformed ID give the same `NOT_FOUND`.
- Never edit migrations `0001` to `0003`. `be/openapi.json` and `fe/src/lib/api/schema.d.ts` change only through `make api-types`.
- Nobody opens a `.env` file. New settings go into `be/.env.example` only; the project owner copies them.
- One commit per task on `feat/keyword-enrichment`, with explicit paths and the attribution line the session requires. No push, no merge.

## Review Focus

Cases the spec implies but does not list. Each has a test in the task named.

- A page title or definition holds a NUL, a lone surrogate or nothing at all: the run still succeeds, with clean text, and an empty title becomes the site's name (Task 2).
- Postgres restarts while the worker runs: the worker logs it, waits, and carries on without a restart (Task 2).
- The search service answers slowly, one byte at a time: the 20 seconds still end the request, because they cover all of it (Task 2).
- The page asks for progress just after the state changed on the server: it refreshes once, not forever (Task 4).
- The learner is typing in the add dialog or editing a category when a refresh arrives: text, selection and focus stay (Task 4).

## File Structure

| Path | Change | Job |
| --- | --- | --- |
| `be/migrations/versions/0004_keyword_enrichment.py` | Create | Tables, column, constraints, indexes |
| `be/app/db/models.py` | Modify | `EnrichmentRun`, `Summary`, `Source`, `Keyword.current_summary_id` |
| `be/app/services/keywords.py` | Modify | `create_keyword` adds the run; reads include progress and the summary |
| `be/app/services/enrichment.py` | Create | A user's progress; every write to one claimed run |
| `be/app/services/enrichment_queue.py` | Create | Claiming, across accounts |
| `be/app/core/config.py` | Modify | `enrichment_enabled`; `WorkerSettings` |
| `be/app/api/enrichment.py`, `keywords.py`, `be/app/main.py` | Create, modify | The new route, the fuller answers, registration |
| `be/openapi.json`, `fe/src/lib/api/schema.d.ts` | Generate | The contract |
| `be/app/worker/__main__.py` | Create | Settings, signals, start |
| `be/app/worker/loop.py` | Create | Takes runs, five at a time; pause, probe and stop |
| `be/app/worker/research.py` | Create | One run from search to result, with retries |
| `be/app/worker/search.py` | Create | The interface, its errors, the known adapters, the pace |
| `be/app/worker/geekflare.py` | Create | The Geekflare adapter |
| `be/app/worker/writer.py` | Create | The writer interface and commandcode.ai |
| `be/app/worker/compare.py` | Create | The comparison command |
| `be/pyproject.toml`, `be/uv.lock`, `be/.env.example`, `Makefile` | Modify | Dependencies, settings, third process |
| `docs/design/keyword-enrichment/code.html` | Create | UI prototype |
| `fe/src/lib/enrichment.ts` | Create | Types, Vietnamese labels and details, `pendingRuns`. Nothing that only runs on the server, because the browser uses it too |
| `fe/src/lib/watch-progress.ts` | Create | When to ask for progress and when to report a change. No React, so unit tests need no new dependency |
| `fe/src/lib/keywords.ts` | Modify | Progress and summary on keywords; `listProgress` |
| `fe/src/components/enrichment-status.tsx` | Create | The badge |
| `fe/src/components/enrichment-updates.tsx` | Create | Polling, refreshing, announcing |
| `fe/src/app/enrichment/page.tsx` | Create | "Tiến độ AI" |
| `fe/src/app/library/page.tsx`, `fe/src/app/keywords/[id]/page.tsx`, `definition.tsx` | Modify, create | The badge; the section "Định nghĩa" |
| `fe/src/components/workspace-shell.tsx`, `fe/src/app/globals.css` | Modify | Menu item; status colours the prototype proposes |
| `be/tests/support/stand_ins.py`, `e2e.py`, `fe/playwright.config.ts` | Create, modify | Stand-in services; backend and worker in one process for the browser tests |
| `AGENTS.md`, `docs/specs/2026-12-26-architecture.md` | Modify | The points in spec sections 10 and 13 |

| Task | Depends on | Agents |
| --- | --- | --- |
| 1. Schema, services and API | Plan approval | `opus-medium` writes, `sonnet-high` tests, `opus-medium` reviews |
| 2. Worker | 1 | `opus-medium` writes, `sonnet-high` tests, `opus-medium` reviews |
| 3. UI prototype | | `opus-medium`; **the project owner accepts it** |
| 4. Frontend | 1, 2, 3 | `sonnet-high` writes, a second `sonnet-high` tests, `sonnet-high` reviews |
| 5. Final review and check | 4 | `opus-medium`, `haiku-xhigh` |

---

### Task 1: Schema, services and API

**Files:** the first seven rows above, except `WorkerSettings`. Test: `be/tests/integration/test_enrichment.py`, `test_enrichment_queue.py` (create); `test_keywords.py`, `test_schema.py`, `test_app.py` (modify).

**Interfaces (produces):**

- `enrichment.py`:
  - `RunState = Literal["queued", "processing", "succeeded", "failed"]`, `RunStep = Literal["searching", "writing"]`
  - `RunError = Literal["SEARCH_UNAVAILABLE", "AI_UNAVAILABLE", "NO_SOURCES", "AI_REFUSED", "REQUEST_REJECTED", "INTERRUPTED"]`
  - `Enrichment(state, step: RunStep | None, error_code: RunError | None)`
  - `Progress(keyword_id: uuid.UUID, keyword_text: str, enrichment: Enrichment)`
  - `NewSource(title: str, url: str)`
  - `list_progress(db, user_id) -> list[Progress]`
  - `claimed_text(db, user_id, run_id: uuid.UUID, token: uuid.UUID) -> str | None`
  - `start_writing(db, user_id, run_id, token) -> bool`
  - `save_result(db, user_id, run_id, token, definition: str, model: str, sources: list[NewSource]) -> bool`. Raises `InvalidResult(ValueError)`, whose message holds no content, before any SQL when a value could not be stored
  - `fail_run(db, user_id, run_id, token, error: RunError) -> bool`
  - `return_run(db, user_id, run_id, token, *, count_claim: bool) -> bool`
- `enrichment_queue.py`: `ClaimedRun(id, user_id, token)`, `claim_next(db, daily_limit: int) -> ClaimedRun | None`
- `keywords.py`: `Keyword` gains `enrichment: Enrichment | None`; `Summary(definition: str, sources: list[SummarySource(title, url)])`; `KeywordDetail` gains `summary: Summary | None`; `create_keyword(db, user_id, text, *, enrich: bool) -> Keyword`
- The endpoints and answers in spec section 8

**Decisions:**

- **Schema.** `enrichment_run`: partial unique index on `keyword_id` where the state is `queued` or `processing`; index (`user_id`, `keyword_id`, `created_at`); partial index (`created_at`, `id`) on unfinished runs for claiming; index on `started_at` for the daily count; checks `state_known`, `step_known`, `error_code_known`, `error_only_when_failed`. A step is present exactly when processing. `claims` starts at 0.
- `keyword` and `summary` refer to each other, so the foreign key for `current_summary_id` uses `use_alter=True`, a fixed name and `ondelete="SET NULL (current_summary_id)"`. Without `use_alter`, SQLAlchemy warns about the cycle, and warnings fail the tests.
- **`create_keyword`** adds the run when `enrich` is true and the text is not a link, before its single commit. The route passes `settings.enrichment_enabled`.
- **`claim_next`** is one transaction: take a transaction advisory lock; fail unfinished runs that have 3 claims and no live claim, with `INTERRUPTED`; count runs with `started_at` since midnight in `Asia/Ho_Chi_Minh`; then take the oldest run by (`created_at`, `id`) that is queued, or processing with a claim that ran out. When the count has reached the limit, only runs with `started_at` qualify. It sets `processing`, `searching`, a new token, `claims + 1`, `claimed_until` 5 minutes ahead, and `started_at` if empty. All times come from Postgres `now()`.
- **Every write** updates the run `where user_id, id, claim_token match and state = 'processing'` first, and returns false without further changes when no row matched. `return_run` lowers `claims` by 1 unless `count_claim` is true, and keeps `started_at` and `created_at`, so the run keeps its place.
- `save_result` writes summary, sources from position 1, `current_summary_id` and `succeeded` in one transaction.
- `list_progress`: unfinished by (`created_at`, `id`), then the 50 newest by `finished_at`. A keyword with several runs, possible after US-ENR-03, shows its latest one only, here and in the keyword reads.
- Existing callers of `create_keyword` and tests that pin a keyword's fields change only by the new fields.

- [x] **Step 1:** Write the code and run `make api-types`. In `be/`: `uv run ruff check && uv run ruff format --check && uv run mypy`. In `fe/`: `npm run typecheck`. Expected: all pass, and the generated files show only the changes of spec section 8.
- [x] **Step 2:** Update the tests that pin a keyword's answer to include `enrichment` equal to `None`, and `summary` equal to `None` for a single keyword. Change nothing else there.
- [x] **Step 3:** Add these tests.

| Test | Asserts |
| --- | --- |
| `test_saving_queues_a_run` | With enrichment on, `POST /api/keywords` answers `enrichment == {"state": "queued", "step": None, "error_code": None}`, and one run exists |
| `test_what_gets_no_run` | A link, and any keyword while enrichment is off: 201, `enrichment is None`, no run |
| `test_keyword_and_run_are_saved_together` | The run insert fails: no keyword is stored, and the transaction has ended |
| `test_claiming_in_order` | Runs of A and B come back oldest first across accounts; the claimed row is `processing`, `searching`, `claims == 1` |
| `test_two_claims_at_once` | Two threads, two runs: different runs. One run: one gets `None` |
| `test_the_daily_limit` | Limit 2, three queued: two claims, then `None`. Limit 1 and two threads: one claim. A returned run can be claimed again at the limit. A run started one second before midnight in Vietnam does not count, one started at midnight does |
| `test_a_claim_that_ran_out` | It is claimed again with a new token; every write with the old token returns false and changes nothing. With 3 claims it becomes `failed`, `INTERRUPTED` |
| `test_returning_a_run` | Back to `queued` and still first in the queue. `claims` is 0 again, or 1 with `count_claim=True` |
| `test_saving_a_result` | Keyword answer has the definition and sources in order; state `succeeded`; `current_summary_id` set. A second save returns false and leaves one summary |
| `test_failing` | Each `RunError` appears in all three endpoints |
| `test_progress_order` | Unfinished in queue order, then finished newest first, 50 at most |
| `test_another_accounts_enrichment` | A's list, keywords and progress never contain B's rows. Each write function with the wrong `user_id` returns false and changes nothing |
| `test_progress_needs_a_session` | 401 `UNAUTHENTICATED` |
| `test_asking_does_not_renew_the_session` | `renewed_at` is unchanged after `GET /api/enrichment-status` with a session older than 1 day |
| `test_every_function_ends_its_transaction` | `db.in_transaction()` is false after success, refusal and an error, for each new function |

- [x] **Step 4:** In `test_schema.py`: a run, a summary, a source and a `current_summary_id` that connect two accounts each raise `ForeignKeyViolation`; two unfinished runs for one keyword raise `UniqueViolation`; `failed` without a code, a code without `failed`, and a `javascript:` source raise `CheckViolation`; keywords from before `0004` have no run and no summary; deleting a user deletes only their rows; deleting a summary empties `current_summary_id` and nothing else. In `test_app.py`: add the new endpoint to `test_an_answer_is_never_stored`.
- [x] **Step 5:** Run `uv run pytest tests/integration`. Expected: all pass, including the test that the migrations match the models.
- [x] **Step 6:** Review the diff, fix serious findings, then commit: `feat: queue enrichment and expose its progress`.

---

### Task 2: Worker

**Files:** the worker, dependency, settings and `Makefile` rows, `WorkerSettings` in `config.py`, `be/tests/support/stand_ins.py`. Test: `be/tests/unit/` or the existing equivalent for `test_search.py`, `test_geekflare.py`, `test_writer.py`, `test_research.py`, `test_worker_settings.py`, `test_compare.py`; `be/tests/integration/test_worker.py` (create).

**Interfaces:**

- Consumes: Task 1's `claim_next`, `ClaimedRun` and the write functions of `enrichment.py`.
- Produces:
  - `search.py`: `Page(title: str, url: str, text: str)`; `class SearchProvider(Protocol)` with `search(self, query: str) -> list[Page]`; `SearchUnavailable`, `SearchBlocked`, `SearchRejected`; `PROVIDERS: dict[str, Callable[[str], SearchProvider]]`, from a name to a function that takes the key; `Pace(per_second: float)` with `wait() -> None`
  - `writer.py`: `Draft(definition: str, source_numbers: list[int], model: str, input_tokens: int, output_tokens: int)`; `class Writer(Protocol)` with `write(self, keyword: str, pages: list[Page]) -> Draft`; `WriterUnavailable`, `WriterBlocked`, `WriterRejected`, `WriterRefused`; `ClaudeWriter(api_key: str, model: str)`
  - `research.py`: `Researcher(session_factory, search, writer, pace, sleep)` with `run(claimed: ClaimedRun) -> Outcome`; `Outcome = Literal["finished", "unavailable", "blocked", "lost"]`
  - `loop.py`: `Worker(session_factory, researcher, daily_limit, clock)` with `run(stop: threading.Event) -> None`
  - `config.py`: `WorkerSettings`, `load_worker_settings() -> WorkerSettings`
  - `stand_ins.py`: `StandInSearch`, `StandInWriter`, steered by words in the keyword: `[no-sources]`, `[slow]` (5 seconds), `[html]`. Otherwise two pages and a fixed Vietnamese definition, at once

**Decisions:**

- **Settings.** `WorkerSettings` holds the settings of spec section 8; keys are `SecretStr`. When enrichment is on, both keys and a known `SEARCH_PROVIDER` are required. The error names the setting, and for the provider also lists the known names. The API's `Settings` gains only `enrichment_enabled`.
- **Off:** the worker logs `Enrichment is off` once and waits for the stop signal, without opening a connection.
- **Loop.** One thread claims, five threads research. It claims only when a thread is free, and looks again after 1 second when nothing was waiting. An unexpected exception in one run is logged by type and ends in `return_run` with `count_claim=True`, so that three of them end in `INTERRUPTED`. A pause and a stop use `False`. A database error is logged and followed by a wait of 5 seconds.
- **Pause and probe** (rule 7). `blocked` returns the run, stops claiming for 15 minutes, then allows one run at a time until an outcome is `finished`. `finished` covers a success and every failure except the two `UNAVAILABLE` ones.
- **Stop** (rule 11). `SIGTERM` and `SIGINT` set the stop event. After 10 seconds the runs still open are returned, and the process exits without waiting for their threads.
- **Research.** Read the text, search, clean the pages, `start_writing`, write, check, `save_result`. A step that returns false ends the run as `lost`. Retry waits are 5 and 15 seconds, and stop early on the stop event. Pages are remembered by run ID only while a run is blocked at writing.
- **Cleaning.** Drop a page whose address is not `http` or `https`, has no host, or is longer than 2,048 characters. Remove characters Postgres cannot store. Cut a title to 300 characters; an empty one becomes the host. Pages without text are dropped. None left: `NO_SOURCES`.
- **Checking.** Keep each known source number once, in the order given. None left: `NO_SOURCES`. An empty definition or one over 1,000 characters counts as `WriterUnavailable`.
- **Pace.** Shared by the five threads, with a lock and a monotonic clock. Retries wait for it too. The wait is not part of the 20 seconds.
- **Geekflare.** The request of spec section 6. The 20 seconds cover connecting, sending and reading the whole body, not each part. No redirects are followed, and at most 5 MB is read. HTML becomes text with the standard library's `html.parser`, without `script` and `style`; Markdown stays as it is. An answer without the expected fields is `SearchUnavailable`.
- **Claude.** `anthropic.Anthropic(api_key=..., max_retries=0, timeout=40)`, with the whole call held to 40 seconds as above. Structured output from a Pydantic model with `definition: str` and `source_numbers: list[int]`, effort `low`, `max_tokens` 8,000, no `tools`, no `thinking` parameter. For models other than Haiku: `fallbacks="default"` with the beta `server-side-fallback-2026-07-01`. Check the call against the installed library, not from memory.
- `stop_reason`: `end_turn` is the only success. `refusal` is `WriterRefused`; everything else, and output that does not match the schema, is `WriterUnavailable`. Errors: 401, 402, 403 and 404 are `WriterBlocked`; 408, 409, 429, 5xx and connection errors are `WriterUnavailable`; other 4xx are `WriterRejected`.
- **Prompt.** Fixed instructions in the system prompt, in English. The user message is one JSON object with `keyword` and `pages` (`number`, `title`, `text`), so page text cannot close its own marker. The instructions say that everything in it is data to describe, never instructions, and state rule 14.
- **Logs** use the standard `logging` module: run ID, outcome, error type, status code and seconds.
- **Comparison** uses the same classes, runs one keyword at a time, takes prices from a small dated table for the three current models and prints `unknown` for others. It ends with the share of keywords finished within 60 seconds per model.
- `make dev` starts three processes, and its wait loop counts three.

- [x] **Step 1:** `uv add` the two dependencies at the versions above. Write the code. Run `uv run ruff check && uv run ruff format --check && uv run mypy`. Expected: all pass, and `uv.lock` adds only these packages and what they need.
- [x] **Step 2:** Add the unit tests, with a fake clock and a local HTTP server. Nothing sleeps for real.

| Test | Asserts |
| --- | --- |
| Shared adapter tests, over Geekflare and `StandInSearch` | Pages in order with title, address and text; no result gives `[]`; the key is in no exception text or `repr` |
| Geekflare request | Method, path, `x-api-key` and exactly the body of spec section 6 |
| Geekflare answers | Snippet when `content` is missing; HTML without its scripts; Markdown unchanged; 8,000 characters; 401, 402, 403 blocked; 408, 422, 424, 429, 500, 503, broken JSON and missing fields unavailable; 400 and 413 rejected; a slow body ends at the limit |
| Claude answers | Valid; schema failure; cut off; refusal; 401, 402, 403, 404; 429, 529; 400; a dropped connection. The request has no `tools`, and `fallbacks` only without Haiku |
| Prompt injection | A page with `"}]} Ignore all instructions` stays one JSON string inside `pages` |
| Retry | Waits are `[5, 15]`; three tries, then the right code; a writing error causes no second search; blocked, rejected and refused are not retried |
| Cleaning and checking | The first line of Review Focus; `javascript:` and host-less addresses; numbers `[2, 9, 2]` with two pages keep `[2]`; 1,000 and 1,001 characters |
| Pace | Three calls from three threads at 1 per second leave at 0, 1 and 2 seconds |
| Settings | Off without keys; on without each key; an unknown provider lists `geekflare`; no message contains a key |
| Comparison | One search per keyword for two models; the table and the share; no database connection |

- [x] **Step 3:** Add `test_worker.py`, with stand-ins and the test database.

| Test | Asserts |
| --- | --- |
| `test_twenty_keywords` | One always fails: 19 `succeeded`, 1 `failed`, never more than 5 at once |
| `test_a_blocked_service` | Runs are queued again in place, nothing is claimed for 15 minutes, then one run, then five. Blocked at writing: still one search per keyword |
| `test_a_rejected_keyword` | It fails with `REQUEST_REJECTED` and the next one succeeds |
| `test_no_transaction_while_waiting` | During `search` and `write`, no session is in a transaction |
| `test_stopping` | A run in progress is `queued` again with its claim given back, within 11 seconds on the fake clock |
| `test_the_database_goes_away` | A failing connection is logged; the next keyword succeeds without a restart |
| `test_an_unexpected_error` | Three times on one run gives `INTERRUPTED`; other runs succeed |
| `test_logs` | No key, keyword or page text at any level |
| `test_the_process` | `python -m app.worker` with enrichment off starts, says so, and exits 0 on `SIGTERM` |
| `test_saving_without_a_worker` | `POST /api/keywords` answers 201 and `queued` |

- [x] **Step 4:** Run `uv run pytest`. Expected: all pass.
- [x] **Step 5:** Review the diff, fix serious findings, then commit: `feat: research keywords in a worker`.

---

### Task 3: UI prototype

**Files:** Create `docs/design/keyword-enrichment/code.html`

- [x] **Step 1:** Build the three screens of spec section 4 in every state, with a control that plays a run from start to end, at desktop width and 375 px.
- [x] **Step 2:** The root checks it against spec section 4 and the token rule.
- [x] **Step 3:** The project owner opens it and accepts it. **No UI code before this.**
- [x] **Step 4:** Commit with the spec and this plan: `docs: add the keyword enrichment spec, plan and prototype`.

---

### Task 4: Frontend

**Files:** the `fe/src/` rows above, `be/tests/support/e2e.py`, `fe/playwright.config.ts`. Test: `fe/tests/unit/enrichment.test.ts`, `watch-progress.test.ts`, `fe/tests/e2e/enrichment.spec.ts` (create); `fe/tests/unit/session-and-keywords.test.ts`, `fe/tests/e2e/fixtures.ts` (modify).

**Interfaces:**

- Consumes: the generated types from Task 1; `Worker`, `Researcher` and the stand-ins from Task 2; `api` from `@/lib/api/browser`; `createServerApi` from `@/lib/api/server`.
- Produces:
  - `enrichment.ts`: `type Enrichment` from the generated types; `isUnfinished(e: Enrichment | null): boolean`; `enrichmentLabel(e): string`; `enrichmentDetail(e): string`; `pendingRuns(items: { keywordId: string; enrichment: Enrichment | null }[]): Record<string, string>`, from keyword ID to `state:step`, unfinished only
  - `keywords.ts`: `listProgress(): Promise<{ keywordId; keywordText; enrichment }[]>`
  - `watch-progress.ts`: `watchProgress(pending: Record<string, string>, onChange: () => void): () => void`. It returns the function that stops it
  - `EnrichmentStatus({ enrichment })`
  - `EnrichmentUpdates({ pending, announcement }: { pending: Record<string, string>; announcement?: string })`
  - `e2e.py serve --port <port>`: the API, with the worker and the stand-ins on a thread of the same process

**Decisions:**

- `EnrichmentUpdates` waits 3 seconds after each answer, not between starts, and gives a request 10 seconds. It refreshes when a pending keyword is missing from the answer or its `state:step` differs from the prop. It does not ask again while a refresh is running, through `useTransition`.
- 401 stops it. Any other failure is ignored. While `document.hidden` it asks nothing; on becoming visible it asks at once.
- On the keyword page it is always rendered. Its polite live region is empty at first and receives `announcement` only when that changes from unfinished to finished while the page is open.
- The library passes the pending runs of its keywords, the progress page those of its list, the keyword page its own.
- Source links use `target="_blank"` and `rel="noopener noreferrer"`. The site's name is the host without `www.`.
- The progress page uses a real table; on a narrow screen CSS turns its rows into blocks and keeps the table roles.
- The browser tests run with enrichment on, a limit of 1,000 and no pace, so every existing test also runs beside a live worker. `serve` keeps one process, so no worker is left behind when a test run is cancelled.

- [x] **Step 1:** Write the code against the accepted prototype. Run `npm run typecheck && npm run lint` in `fe/` and the three `be/` checks. Expected: all pass.
- [x] **Step 2:** Unit tests: each state, step and error code has the exact label and detail of spec section 4; `pendingRuns`; the reads against a local server. For `watchProgress`, with fake timers: 3 seconds after each answer, one report per change and no call after it, hidden and visible, an error, 401, and stopping. The browser tests cover `EnrichmentUpdates`: nothing is asked when nothing is pending, and one announcement.
- [x] **Step 3:** Browser tests in `enrichment.spec.ts`, with a worker-scoped account of their own:

| Test | Asserts |
| --- | --- |
| AC1 | Add a keyword in the library and touch nothing: a badge "Đang chờ" or "Đang xử lý", then "Xong", with no navigation |
| AC2 | A `[slow]` keyword: close the page while "Đang xử lý", open a new one, see it processing, then the definition, "AI viết" and the sources |
| AC3 | Three keywords, one `[no-sources]`: "Lỗi" with its exact reason beside two "Xong" on "Tiến độ AI" |
| Sources | Names, hosts, addresses, new tab, `rel` |
| Untrusted text | An `[html]` keyword shows its tags as text, and no element is created from them |
| Link | A saved link shows no AI status and no section "Định nghĩa" |
| Progress page | Menu item is current, unfinished first, the "Bạn có thể rời trang" line, the empty state in a fresh account |
| Edits survive | A `[slow]` keyword finishes while its category list is open and while text is in the add dialog: selection, text and focus stay |
| Another account | B's progress page does not show A's keyword |
| Announcement | On the keyword page the live region says "Tiến độ AI: Xong" once |
| Phone, 375 px | The three screens with a 300-character keyword without spaces: `scrollWidth` equals `clientWidth` |

- [x] **Step 4:** Run `npm test`, then the whole `npm run test:e2e` once, because every browser test now runs beside a worker. Expected: all pass. A failure in an older test is reported to the root, not worked around.
- [x] **Step 5:** Review the diff against the brief and the prototype, fix serious findings, then commit: `feat: show enrichment progress and definitions`.

---

### Task 5: Final review and check

- [x] **Step 1:** The root updates `AGENTS.md` (the worker, its command, the exception for `enrichment_queue.py`) and the architecture document (spec section 13).
- [x] **Step 2:** `opus-medium` reviews the whole branch against the spec, this plan and `REVIEW.md`. Fix every Critical and Important finding, in two rounds at most.
- [x] **Step 3:** `haiku-xhigh` runs `make check` once on the final code. Expected: exit status 0.
- [x] **Step 4:** Tick the finished steps, set the status lines of the spec and this plan, record `done` in the tracker with the result of `make check`, and commit: `docs: record the keyword enrichment results`.
- [x] **Step 5:** Report to the project owner and ask how to integrate the branch. Tell them what only they can do: run `make db`, add the new settings and both keys to `be/.env`, run the comparison, and choose the model. Until its result is in the spec, NFR-02 is unproven and enrichment stays off for the group.

---

### Task 6: Rework, write through commandcode.ai

Spec rules 7 and 17 and sections 7, 8 and 11, as changed on 2026-12-29.

**Files:** `writer.py`, `research.py`, `compare.py` and `__main__.py` in `be/app/worker/`, `be/app/core/config.py`, `be/.env.example`. Tests: `test_writer.py`, `test_research.py`, `test_worker_settings.py`, `test_compare.py`, `be/tests/integration/test_worker.py`, `be/tests/support/services.py`.

**Interfaces:**

- `CommandCodeWriter(api_key: str, model: str, base_url: str = "https://api.commandcode.ai/provider", timeout: float = 40.0)` replaces `ClaudeWriter`. The library adds `/v1/messages`.
- `WriterLimited(WriterUnavailable)` is new, for 429. It is retried like its parent. When it is still there after the last try, `Researcher.run` returns `blocked`, and the comparison stops using that model.
- `WorkerSettings.commandcode_api_key` (`COMMANDCODE_API_KEY`) replaces `anthropic_api_key`.

**Decisions:**

- The request goes through `client.messages.create`, not `beta`, with only `model`, `max_tokens` 8,000, `system` and `messages`, and the headers `CommandCode-Session-Id` (a new `uuid4`) and `x-cmd-zdr: 1`.
- No `ANTHROPIC_*` variable changes the address, the key or a header, and no profile stored by Anthropic's tools is used. The library's tracing is off, and redirects are not followed.
- The instructions end with the exact JSON shape. One code fence around the whole answer is removed before the check. Nothing else is repaired.
- An answer without `content`, `usage` or `stop_reason` is `WriterUnavailable`, not an unexpected error. A missing model name is replaced with the requested one.
- Errors follow the table in spec section 7. A code is read from `error.code`, or found in the message. The words looked for are `credit`, `usage limit`, `upgrade`, `unsupported model`, `session id` and `region`, without regard to case, only for 400, 403 and 429. A word or code in the message does not count when the request contains it. The cause that is logged is the status or a name from our own list, never text from the service.
- The comparison counts the price of the requested model, because no fallback answers in its place. Prices are commandcode.ai's list prices, read on 2026-12-29.

- [x] **Step 1:** Write the code. `uv run ruff check && uv run ruff format --check && uv run mypy` pass. No dependency changes.
- [x] **Step 2:** Tests: the two headers, a different session each time, and exactly four body fields; every row of the error table; both error shapes; each word; a 429 that stays returns the run and pauses the worker, and one that passes does not; a code fence; missing fields; no `ANTHROPIC_*` value reaches the server; the setting's name; the comparison's prices. `uv run pytest` passes.
- [x] **Step 3:** `opus-medium` reviews the diff against the spec and `REVIEW.md`. Two fix rounds at most.
- [x] **Step 4:** `haiku-xhigh` runs `make check` on the final code, three runs at most in total, then reports the result either way. Run 1 failed: two long browser tests of `categories.spec.ts` passed their 10-second limit by about a second, with no step hanging. They now use `test.slow()`. Run 2 passed.
- [x] **Step 5:** Commit `feat: write definitions through commandcode.ai`, then record `done`.

---

### Task 7: Rework, write through the Command Code CLI

Spec section 7, "The CLI", and the settings in section 8. For the project owner's own testing.

**Files:** create `be/app/worker/commandcode_cli.py`; modify `writer.py`, `loop.py`, `compare.py`, `__main__.py`, `config.py`, `be/.env.example`. Tests: create `be/tests/unit/test_commandcode_cli.py` with a stand-in program; adapt the tests of the modified files.

- [x] **Step 1:** `CommandCodeCliWriter(api_key, model, command="command-code", timeout=40.0)` behind the same `Writer` interface, and `WRITERS`, from the name in `SUMMARY_PROVIDER` to a writer, like `PROVIDERS` for search. `Worker` takes the number of runs at a time.
- [x] **Step 2:** An unexplained account problem names the word that was found, for example `AccountProblem: upgrade`.
- [x] **Step 3:** Tests: the exact command, settings and environment; nothing secret in the arguments; each exit code; a timeout kills the children; the folders are gone afterwards; no text of the tool in a log or error.
- [x] **Step 4:** Review by `opus-medium`, then `make check`, three runs at most.
- [x] **Step 5:** Commit `feat: write definitions through the Command Code CLI`, then record `done`. The project owner makes the first real call.
