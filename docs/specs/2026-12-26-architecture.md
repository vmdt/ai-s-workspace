# AI Study Workspace architecture

Date: 2026-12-26. Status: first version approved 2026-12-26. Revised 2026-12-26 for the [frontend and backend split](2026-12-26-fe-be-split.md), approved the same day. Revised 2026-12-29 with the decisions of [US-ENR-01](2026-12-27-keyword-enrichment.md).
Scope: the shared architecture for the 21 MVP stories. Each story gets its own spec, starting with [sign-in (US-CAP-01)](2026-12-26-sign-in.md).
Source requirements: [Notion backlog](https://app.notion.com/p/44147eb4cb2181bab4beedd4e4b5c6f4), [requirements document (Vietnamese)](https://claude.ai/artifact/B9HU4Etj8cx1U4qG8Ffreb), [mock UI](https://claude.ai/artifact/VjoxuNQ9k1BFpYeAe1tpCz).

## 1. Goals

A study tool for daily use: capture a keyword in seconds, let AI research it and write a summary with sources, organize it, and explore it as a mind map.

The first release serves the project owner and a small invited group. Each person has a private workspace with no sharing.

**The architecture must guarantee that**

- One person can never read another person's data (NFR-05).
- Adding a keyword always works, even when AI fails or the quota is used up (BR-05).
- AI never overwrites what the learner wrote or chose (BR-02).
- AI cost has a ceiling (FR-ENR-05).

**Out of scope:** public sign-up, collaboration, mobile app, flashcards, import, payments.

**It has failed if** data leaks between accounts, a learner's notes are lost, or AI invents a source.

## 2. Assumptions with numbers

| Assumption | Value | If it is wrong |
| --- | --- | --- |
| Number of users | 20 at most | At a few hundred, revisit worker count and the cost ceiling |
| Keywords per user | 5,000 at most (NFR-03) | Around 100,000, search needs a dedicated index |
| Enrichment runs | 50 per user per day (AS-03) | AI cost grows in proportion |
| Quota reset time | Midnight, Vietnam time | Configuration change only |
| Start of the 60 seconds in NFR-02 | When processing starts, excluding time in the queue | More jobs must run in parallel |

20 users who each use all 50 runs make 1,000 runs a day. So besides the personal quota there is a **system-wide daily ceiling**, set by configuration.

The requirements document still marks the NFR figures as "awaiting confirmation". This design uses them as written.

## 3. Approaches considered

| Approach | Gains | Costs |
| --- | --- | --- |
| 1. One TypeScript codebase, two processes | One language. A keyword and its AI job are saved in one transaction | AI work stays in TypeScript. UI and backend are tied together |
| 2. Next.js with Supabase | Built-in sign-in, account dashboard and Row Level Security | Access rules live in SQL and are harder to test. More vendor lock-in. Free projects can be paused; Pro starts at 25 USD/month |
| **3. Separate Next.js frontend and Python backend (chosen)** | A clear boundary, and Python for the AI work. A keyword and its AI job are still saved in one transaction, because the queue stays in Postgres | Two languages, an API contract to maintain, and our own sign-in code |

The project owner first chose approach 1, then replaced it with approach 3 on 2026-12-26, after the first story. Redis was part of approach 3 originally and was dropped, because a small group does not need it.

## 4. Components

```mermaid
flowchart LR
  U[Learner] --> F
  A[Administrator] --> C[Account commands]
  subgraph S[AI Study Workspace]
    F[Frontend: Next.js]
    B[API: Python]
    C
    K[Worker: Python]
    D[(Postgres)]
  end
  F --> B
  B --> D
  C --> D
  K --> D
  K --> T[Web search service]
  K --> L[LLM service]
```

| Component | Responsibility | Introduced in |
| --- | --- | --- |
| Frontend | UI only. Forwards browser API calls to the API | US-CAP-01 |
| API | Sign-in, business rules, reading and writing data, queueing AI jobs | US-CAP-01 |
| Account commands | Create accounts, reset passwords | US-CAP-01 |
| Postgres | Data, sessions and the job queue | US-CAP-01 |
| Worker | Takes jobs, calls search and the LLM, saves results | US-ENR-01 |

The frontend never opens a database connection. Neither the frontend nor the API calls the LLM or the search service. Only the worker holds those API keys, so they cannot reach the browser.

### Technology

| Part | Choice | Reason |
| --- | --- | --- |
| Frontend | TypeScript, Node 24, Next.js 16 (App Router), Tailwind CSS 4 | Already built and tested |
| Backend | Python 3.14, FastAPI, Pydantic | Generates the API contract from the code |
| Database | Postgres 18, SQLAlchemy 2, Alembic | Mature, with typed queries and reviewed migrations |
| Sign-in | Our own code, Argon2id through `argon2-cffi` | See ADR-010 |
| Job queue | Postgres, `enrichment_run` rows claimed with `for update skip locked` | No Redis and no queue library. The row that shows progress is also the job |
| Web search | Geekflare, behind an adapter | The project owner has free credit. Another service needs one adapter file and two settings |
| LLM | commandcode.ai, through `anthropic`, whose format it accepts. The model is a setting | The project owner picks it after comparing models on the same keywords |
| API types | `openapi-typescript`, `openapi-fetch` | The frontend fails its type check when the contract changes |
| Mind map | React Flow (`@xyflow/react`) | MIT license. We build branch collapsing ourselves, because the ready-made example is in the paid Pro package |
| Tests | Pytest, Vitest, Playwright | Backend against real Postgres, frontend units, and end-to-end |

A library is installed only in the first story that needs it.

### Code layout

```
fe/            Next.js: pages, components, API client
be/app/api/    HTTP routes; no direct database queries
be/app/services/  business rules and all queries on user data
be/app/worker/ AI jobs, reuses be/app/services (from US-ENR-01)
be/app/cli/    account commands and sample data
be/migrations/ database migrations
```

The full layout is in the [split spec](2026-12-26-fe-be-split.md).

## 5. Data isolation rules (NFR-05)

1. Every domain table has a required `user_id` column.
2. Only the backend connects to the database, and its HTTP routes contain no queries. Ruff blocks database imports in `be/app/api/`.
3. Every function that reads or writes a user's data takes `user_id` right after the database session. In the API it always comes from the session, never from data the browser sends. One exception: `enrichment_queue.py` claims the next run across accounts, because the queue is shared. It reads only `enrichment_run`, returns the run's `user_id`, and only the worker may import it.
4. Every API endpoint that needs sign-in checks the session itself. The frontend redirects signed-out visitors for convenience only. `proxy.ts` forwards requests and makes no access decisions.
5. Foreign keys between domain tables include `user_id`, so the database refuses to connect data from two accounts.
6. Someone else's data and data that does not exist give the same "not found" result.
7. Every new feature has at least one cross-account test.

## 6. Browser and server communication

- **Reads:** pages are rendered on the frontend server, which calls the API with the learner's session cookie.
- **Writes:** the browser calls `/api/*` on the frontend's address, and `proxy.ts` forwards it. No CORS is needed.
- **Origin check:** the API refuses a request that changes something unless its `Origin` header is the app's own address.
- **AI progress:** `GET /api/enrichment-status`, polled every 3 seconds while a job is active. No WebSocket.
- **Sign-in:** `/api/auth/*`, handled by the API.
- **Caching:** every API answer carries `Cache-Control: no-store`, so no cache can hand one learner's data to another.
- **Contract:** generated from the backend code. An error is `{"error": {"code", "field"}}` and never contains UI text.

| Error code | Meaning |
| --- | --- |
| `UNAUTHENTICATED` | Not signed in, or the session expired |
| `NOT_FOUND` | Does not exist, or belongs to another account |
| `INVALID_INPUT` | Invalid data, with the field name |
| `BODY_TOO_LARGE`, `METHOD_NOT_ALLOWED` | The request itself is wrong. The app never sends one |
| `DUPLICATE` | Already exists, with the ID of the existing item |
| `CONFLICT` | The data changed, so the action no longer applies |
| `INVALID_CREDENTIALS` | Wrong email or password |
| `RATE_LIMITED` | Too many attempts |
| `FORBIDDEN_ORIGIN` | The request did not come from the app |
| `UNAVAILABLE`, `INTERNAL` | The database does not answer, or something unexpected failed |

## 7. Data model

This is the overall direction. Each story creates only the tables and columns it needs. US-CAP-02 settles the `keyword` columns.

```mermaid
erDiagram
  USER ||--o{ KEYWORD : owns
  USER ||--o{ CATEGORY : owns
  USER ||--o{ TAG : owns
  USER ||--o{ FOLDER : owns
  USER ||--o{ DAILY_USAGE : uses
  FOLDER |o--o{ FOLDER : contains
  FOLDER |o--o{ KEYWORD : holds
  CATEGORY |o--o{ KEYWORD : groups
  KEYWORD ||--o{ KEYWORD_TAG : has
  TAG ||--o{ KEYWORD_TAG : labels
  KEYWORD ||--o{ ENRICHMENT_RUN : runs
  ENRICHMENT_RUN ||--o| SUMMARY : produces
  SUMMARY ||--o{ SOURCE : cites
  KEYWORD ||--o{ MAP_NODE : maps
  MAP_NODE ||--o| NODE_LAYOUT : placed
  KEYWORD ||--o{ NOTE : has
  MAP_NODE |o--o{ NOTE : has
  KEYWORD ||--o{ KEYWORD_LINK : connects
```

| Table | Key points | Covers |
| --- | --- | --- |
| `keyword` | `text` is the original text. `normalized_text` detects duplicates and is unique per user among keywords that are not deleted. `search_text` supports search without diacritics. `study_status` is separate from AI progress. `current_summary_id` points to the summary in use | BR-01, FR-ORG-04, FR-ORG-05 |
| `category`, `tag` | The normalized name is unique per user. Deleting a category moves its keywords to Uncategorized | FR-ORG-02, BR-04 |
| `keyword`, `keyword_tag` | Category and tag assignments record their origin, `ai` or `user`. AI may replace only values with origin `ai` | BR-02, FR-ORG-01 |
| `folder` | `parent_id`. Moves that create a cycle are refused. Deleting a folder moves its keywords to the parent, or to No folder at the top level | FR-ORG-03, BR-04, AS-08 |
| `enrichment_run` | At most one unfinished run per keyword. A failed run has an `error_code`, which the frontend turns into text | FR-ENR-01, FR-ENR-03 |
| `summary` | Each successful run creates a new version. The old one is replaced only after the new one is saved | FR-ENR-02, FR-ENR-03 |
| `source` | Page name and URL come from real search results | BR-03 |
| `note` | Fully separate from `summary`. AI never writes to this table | BR-02 |
| `map_node` | Origin `ai` or `user`, an edited flag and a deleted flag. Re-enrichment leaves alone every node the learner added, edited or deleted | FR-MAP-01, FR-MAP-04 |
| `node_layout` | Position and collapsed state, separate from knowledge content | FR-MAP-02 |
| `keyword_link` | Unique per keyword pair, regardless of direction. Has an origin, label, reason and status: `suggested`, `accepted` or `dismissed` | FR-ENR-04, FR-MAP-06 |
| `daily_usage` | Runs used per user per day | FR-ENR-05 |

### Keyword normalization

- **Duplicates:** Unicode NFC, trim, collapse repeated whitespace, lowercase. Vietnamese diacritics are kept, so "bán" differs from "bàn".
- **Search:** the same, then remove diacritics and turn "đ" into "d", so "hoc may" finds "học máy".
- **Synonyms:** wave 3 only compares initials, for example "ML" with "Machine Learning". This is a suggestion; the learner can still create the keyword.

### Delete and undo

Deleting a keyword only sets `deleted_at`, so Undo restores its notes and links too. The data is removed for good after 24 hours. If the learner has added the same keyword again in the meantime, Undo returns `CONFLICT`.

## 8. AI enrichment flow

This section sets the frame for wave 3 onward. [US-ENR-01](2026-12-27-keyword-enrichment.md) builds the first part, without the personal quota (US-ENR-05) and without several meanings (US-ENR-02).

```mermaid
sequenceDiagram
  actor U as Learner
  participant W as API
  participant D as Postgres
  participant K as Worker
  participant X as Search and LLM
  U->>W: Add a keyword
  W->>D: Save keyword and its queued run in one transaction
  W-->>U: Keyword saved
  K->>D: Take the run, check the quota
  alt No runs left
    K->>D: Set to waiting for quota
  else Runs left
    K->>D: Charge one run, set to processing
    K->>X: Search the web, then summarize
    alt Valid result
      K->>D: Save summary and sources, mark as succeeded
    else Temporary error
      K->>X: Retry after 5 seconds, then 15 seconds
    else Retries used up
      K->>D: Mark as failed, keep the old summary
    end
  end
  U->>W: Ask for progress every 3 seconds
```

- **States:** `queued`, `processing`, `succeeded`, `failed`, `waiting_quota`. They live in the database, so closing the browser loses nothing.
- **No duplicate work:** a worker that receives the same run again continues it and never creates a second summary.
- **Quota:** charged once per run, with a single conditional update. Automatic retries cost nothing extra. At reset time, waiting runs are queued again in their original order.
- **Parallelism:** the worker runs 5 jobs at a time. One failure does not affect the others.
- **Timeouts:** 20 seconds for search, which also reads the pages, and 40 seconds for the LLM.
- **Real sources:** search results are numbered. The LLM returns only numbers, and the system fills in the page name and URL. Unknown numbers are dropped. With no source left, the run fails with `NO_SOURCES`, so nothing without a source is shown.
- **Web content is untrusted data:** the LLM gets no tools. Its output must match a fixed schema before it is saved, is shown as plain text, and may only carry `http` or `https` links.
- **Several meanings:** the result is a list of meanings. The learner picks one, and only then does the system write the summary.

`python -m app.worker.compare` measures Vietnamese quality, speed and price of several models on the same keywords.

## 9. Mind map

- At most 150 nodes are visible at once (AS-06). Beyond that, distant branches start collapsed and show how many nodes they hide.
- The server returns every node of the map. Collapsing, searching and filtering happen in the browser.
- AI links and learner links differ by line style and label, not by color alone.

## 10. Operations

- **Locally:** Postgres runs in Docker Compose.
- **Hosting:** Railway, with four services: frontend, API, worker and Postgres. Only the frontend is public. The earlier estimate of 5–15 USD/month was for three services, so measure it again in the deployment story. It excludes AI and backup storage. The [Hobby plan](https://docs.railway.com/pricing/plans) costs 5 USD and includes 5 USD of usage.
- **Backups:** [Railway backup schedules](https://docs.railway.com/ai/agent-database-tools) need the Pro plan. On Hobby, a daily job runs `pg_dump` and stores the file elsewhere. A restore must succeed in a trial before the first user is invited.
- **Migrations:** run before a new version receives traffic. A failed migration stops the deployment.
- **Logs:** never contain passwords, cookies, note content or API keys.

Prices and limits were checked on 2026-12-26.

## 11. Architecture decisions

| ADR | Decision | Requirements | Status | Revisit when |
| --- | --- | --- | --- | --- |
| 001 | One codebase with a web process and a worker process | FR-ENR-01 | Superseded by 007 | |
| 002 | Job queue in Postgres with pg-boss | FR-ENR-01, NFR-02 | Superseded by 008 | |
| 003 | An administrator issues accounts; sign-up is disabled | FR-CAP-01 | Accepted | The product opens to strangers |
| 004 | Isolation through code, foreign keys and tests, without Row Level Security for now | NFR-05 | Accepted | A client connects to the database directly, or a test finds a leak |
| 005 | Polling every 3 seconds instead of WebSocket | FR-ENR-01 | Accepted | Updates must arrive in under 1 second |
| 006 | Summaries are versioned and separate from learner content | BR-02 | Accepted | Old versions take too much storage |
| 007 | Next.js frontend and Python backend in separate directories | FR-ENR-01 | Accepted | Keeping two languages costs more than it gives |
| 008 | Job queue in Postgres. A job is added in the same transaction as its keyword | FR-ENR-01, NFR-02 | Accepted | The queue slows down ordinary queries |
| 009 | The browser reaches the API only through the frontend | NFR-05 | Accepted | A non-web client appears |
| 010 | Our own small sign-in code instead of a library | FR-CAP-01, NFR-05 | Accepted | Google sign-in, email links or two-step verification is needed |

**Consequences to note**

- ADR-008: if Postgres goes down, both the app and the queue stop.
- ADR-009: if the frontend is down, the API is unreachable too.
- ADR-010: we maintain sessions, password hashing and the attempt limit. We considered `fastapi-users`, but it centers on self-service sign-up and email flows that ADR-003 excludes.
- ADR-003: the administrator has to create accounts and reset passwords by hand.
- ADR-004: the database will not stop a query that forgets `user_id`. The import rule and the cross-account tests are the safeguard.

## 12. Risks

| Risk | Likelihood | Impact | Mitigation |
| --- | --- | --- | --- |
| Data leaks between accounts | Low | Very high | Section 5, cross-account tests for every feature |
| A flaw in our own sign-in code | Low | Very high | Few features, a test for each rule, separate review |
| AI cost exceeds expectations | Medium | High | Personal quota, system-wide ceiling, finish US-ENR-05 before the group gets AI |
| A web page contains instructions that trick the LLM | Medium | Medium | No tools, schema validation, plain-text display |
| Data loss without backups | Medium | Very high | Daily `pg_dump`, trial restore |
| Enrichment takes longer than 60 seconds | Medium | Medium | Measure early in US-ENR-01, read fewer pages |

## 13. Backlog updates needed

1. Notes on a keyword have no story. The data model leaves room for them.
2. The whole-library mind map has no story, although US-MAP-05 needs it.
3. The sign-in mock shows self-service "Tạo tài khoản" (create account) and "Quên mật khẩu" (forgot password), which no longer fit ADR-003.
4. Signing out has no story. The US-CAP-01 spec adds it.

None of these block US-CAP-01.
