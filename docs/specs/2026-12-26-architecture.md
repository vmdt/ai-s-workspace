# AI Study Workspace architecture

Date: 2026-12-26. Status: approved 2026-12-26.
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
| **1. One codebase, two processes (chosen)** | A keyword and its AI job are saved in one transaction. Everything runs locally. Easy to change hosts | Our code must enforce data isolation. We handle backups |
| 2. Next.js with Supabase | Built-in sign-in, account dashboard and Row Level Security | Access rules live in SQL and are harder to test. More vendor lock-in. Free projects can be paused; Pro starts at 25 USD/month |
| 3. Separate frontend, backend and Redis | Each part scales on its own | More to operate than a small group needs |

The project owner chose approach 1 on 2026-12-26.

## 4. Components

```mermaid
flowchart LR
  U[Learner] --> W
  A[Administrator] --> C[Account commands]
  subgraph S[AI Study Workspace]
    W[Web: Next.js]
    C
    K[Worker: Node.js]
    D[(Postgres)]
  end
  W --> D
  C --> D
  K --> D
  K --> T[Web search service]
  K --> L[LLM service]
```

| Component | Responsibility | Introduced in |
| --- | --- | --- |
| Web | UI, sign-in, reading and writing data, queueing AI jobs | US-CAP-01 |
| Account commands | Create accounts, reset passwords | US-CAP-01 |
| Postgres | Data, sessions and the job queue | US-CAP-01 |
| Worker | Takes jobs, calls search and the LLM, saves results | US-ENR-01 |

The web process never calls the LLM or the search service. Only the worker holds those API keys, so they cannot reach the browser.

### Technology

| Part | Choice | Reason |
| --- | --- | --- |
| Language, runtime | TypeScript, Node 24 | Current pg-boss and Vitest need Node 22.12 or later |
| Web | Next.js 16 (App Router), Tailwind CSS 4 | UI and server in one project |
| Database | Postgres 18, Drizzle ORM | pg-boss can join a Drizzle transaction |
| Sign-in | Better Auth 1.7 | Self-hosted, stores data in Postgres, MIT license |
| Job queue | pg-boss 12 | Lives in Postgres, so no Redis |
| Mind map | React Flow (`@xyflow/react`) | MIT license. We build branch collapsing ourselves, because the ready-made example is in the paid Pro package |
| Tests | Vitest, Playwright | Unit, integration against real Postgres, and end-to-end |

A library is installed only in the first story that needs it.

### Code layout

```
src/app/       pages and routes; no direct database queries
src/server/    database, sign-in, domain logic; server only
src/worker/    background process, reuses src/server (from US-ENR-01)
scripts/       account commands and sample data
```

## 5. Data isolation rules (NFR-05)

1. Every domain table has a required `user_id` column.
2. Only code in `src/server/` and `scripts/` may import the database. ESLint blocks it elsewhere.
3. Every function that reads or writes a user's data takes `userId` as its first parameter. In the web process it always comes from the session, never from data the browser sends.
4. Every page and every action checks the session itself. We do not rely on layouts or `proxy.ts`: the [Next.js documentation](https://nextjs.org/docs/app/getting-started/proxy) advises against Proxy as a full authorization solution.
5. Foreign keys between domain tables include `user_id`, so the database refuses to connect data from two accounts.
6. Someone else's data and data that does not exist give the same "not found" result.
7. Every new feature has at least one cross-account test.

## 6. Browser and server communication

- **Reads:** pages are rendered on the server.
- **Writes:** Server Actions that return `{ ok: true, data }` or `{ ok: false, code }`.
- **AI progress:** `GET /api/enrichment-status`, polled every 3 seconds while a job is active. No WebSocket.
- **Sign-in:** `/api/auth/*`, handled by Better Auth.

| Error code | Meaning |
| --- | --- |
| `UNAUTHENTICATED` | Not signed in, or the session expired |
| `NOT_FOUND` | Does not exist, or belongs to another account |
| `INVALID_INPUT` | Invalid data, with the field name |
| `DUPLICATE` | Already exists, with the ID of the existing item |
| `CONFLICT` | The data changed, so the action no longer applies |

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
| `enrichment_run` | At most one unfinished run per keyword | FR-ENR-01, FR-ENR-03 |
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

This section sets the frame for wave 3 onward. US-ENR-01 gets its own spec.

```mermaid
sequenceDiagram
  actor U as Learner
  participant W as Web
  participant D as Postgres
  participant K as Worker
  participant X as Search and LLM
  U->>W: Add a keyword
  W->>D: Save keyword, run and job in one transaction
  W-->>U: Keyword saved
  K->>D: Take the job, check the quota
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
- **Timeouts:** 10 seconds for search, 40 seconds for the LLM.
- **Real sources:** search results are numbered. The LLM returns only numbers, and the system fills in the page name and URL. Unknown numbers are dropped. With no source left, the summary is labeled as having no verified source.
- **Web content is untrusted data:** the LLM gets no tools. Its output must match a fixed schema before it is saved, is shown as plain text, and may only carry `http` or `https` links.
- **Several meanings:** the result is a list of meanings. The learner picks one, and only then does the system write the summary.

The LLM and search providers are chosen in the US-ENR-01 spec, based on measured Vietnamese quality, speed and price.

## 9. Mind map

- At most 150 nodes are visible at once (AS-06). Beyond that, distant branches start collapsed and show how many nodes they hide.
- The server returns every node of the map. Collapsing, searching and filtering happen in the browser.
- AI links and learner links differ by line style and label, not by color alone.

## 10. Operations

- **Locally:** Postgres runs in Docker Compose.
- **Hosting:** Railway, with three services: web, worker and Postgres. Estimated at 5–15 USD/month, excluding AI and backup storage. The [Hobby plan](https://docs.railway.com/pricing/plans) costs 5 USD and includes 5 USD of usage.
- **Backups:** [Railway backup schedules](https://docs.railway.com/ai/agent-database-tools) need the Pro plan. On Hobby, a daily job runs `pg_dump` and stores the file elsewhere. A restore must succeed in a trial before the first user is invited.
- **Migrations:** run before a new version receives traffic. A failed migration stops the deployment.
- **Logs:** never contain passwords, cookies, note content or API keys.

Prices and limits were checked on 2026-12-26.

## 11. Architecture decisions

| ADR | Decision | Requirements | Status | Revisit when |
| --- | --- | --- | --- | --- |
| 001 | One codebase with a web process and a worker process | FR-ENR-01 | Accepted | Separate teams need to work independently, or a non-web client appears |
| 002 | Job queue in Postgres with pg-boss | FR-ENR-01, NFR-02 | Accepted | The queue slows down ordinary queries |
| 003 | An administrator issues accounts; sign-up is disabled | FR-CAP-01 | Accepted | The product opens to strangers |
| 004 | Isolation through code, foreign keys and tests, without Row Level Security for now | NFR-05 | Accepted | A client connects to the database directly, or a test finds a leak |
| 005 | Polling every 3 seconds instead of WebSocket | FR-ENR-01 | Accepted | Updates must arrive in under 1 second |
| 006 | Summaries are versioned and separate from learner content | BR-02 | Accepted | Old versions take too much storage |

**Consequences to note**

- ADR-002: if Postgres goes down, both the web app and the queue stop.
- ADR-003: the administrator has to create accounts and reset passwords by hand.
- ADR-004: the database will not stop a query that forgets `user_id`. ESLint and the cross-account tests are the safeguard.

## 12. Risks

| Risk | Likelihood | Impact | Mitigation |
| --- | --- | --- | --- |
| Data leaks between accounts | Low | Very high | Section 5, cross-account tests for every feature |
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
