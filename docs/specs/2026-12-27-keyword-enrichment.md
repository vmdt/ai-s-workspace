# Enrich keywords automatically and show progress (US-ENR-01)

**Tracking ID:** keyword-enrichment

Date: 2026-12-27. Status: approved by the project owner on 2026-12-27, built on 2026-12-29. Rework approved and built on 2026-12-29: definitions are written through commandcode.ai instead of Anthropic's own API (section 7). Second rework, same day: also through its command-line tool, for the project owner's own testing. The model comparison (NFR-02) is still open.
Story: [US-ENR-01 in Notion](https://app.notion.com/p/44147eb4cb2181fcbca2da762a966120). Requirements: FR-ENR-01, NFR-02, NFR-05, BR-02, BR-03, BR-05. Confirmed assumption: AS-02.
Shared architecture: [2026-12-26-architecture.md](2026-12-26-architecture.md), section 8.

## 1. Purpose

After a learner saves a keyword, research starts by itself. They carry on with something else, and find a short definition with real sources when they come back.

It has failed if saving a keyword ever waits for AI or fails because of it, if a source is shown that the search did not return, or if one account can see another account's progress.

The project owner also asked for a search service that is easy to replace: Geekflare now, perhaps Brave or Tavily later.

## 2. Scope

**Included**

- A worker process that researches each new keyword.
- A search adapter, with Geekflare as the first one.
- Progress on the library, on the keyword's page, and on a new page "Tiến độ AI" (AI progress).
- The result: a short Vietnamese definition with its sources, on the keyword's page.
- A daily limit for the whole system, and a switch that turns enrichment off.
- A command that compares AI models on sample keywords.

**Not included**

| Left out | Where it belongs |
| --- | --- |
| Key concepts, examples, related keywords, choosing between several meanings, a summary with no verified source | US-ENR-02 |
| Retry and re-enrichment buttons, keeping an old summary | US-ENR-03 |
| The personal quota, its bar and `waiting_quota` | US-ENR-05 |
| Cancelling a queued keyword, which the mock shows | No story |
| Adapters for Brave or Tavily | Written when the project owner switches |
| Researching links | See rule 3 |
| Keywords saved before this feature, or while it is off | US-ENR-03 can start them by hand |

US-ENR-05 must still be finished before the group gets AI.

## 3. Approaches considered

**Who searches and who writes**

| Approach | Trade-off |
| --- | --- |
| **A search service behind an adapter, then a model writes (chosen by the project owner)** | Two accounts. The search service can be replaced alone, and the model gets no tools while it reads untrusted pages |
| Claude searches with its built-in tool | One account, but search and writing can no longer be replaced separately, and the model gets a tool |
| Geekflare's `groundedAnswer`, which returns an answer with sources | One account. But the answer has no fixed structure, its language cannot be set, and the AI provider is not named. US-ENR-02 could not build on it |

**Who runs the model** (rework, 2026-12-29)

| Approach | Trade-off |
| --- | --- |
| **commandcode.ai's API, in the format of Anthropic's (chosen by the project owner)** | One key for Claude and several open models, and the same library. But one more company sees the texts, and its documents promise neither a fixed answer format nor a fallback for refusals |
| **commandcode.ai's command-line tool (CLI), next to its API (chosen by the project owner for testing)** | Works with the 1 USD Go plan, which has no API access. But it is a coding agent with tools, so it must be locked down, it adds about 8,000 tokens of its own instructions, and Go includes no Claude model |
| Anthropic's own API, as first built | Enforces the answer format and has a fallback for refusals, but offers only Claude |
| Both, chosen by a setting | Two sets of errors and tests to maintain, for a choice nobody asked for |

**How a search service is replaced**

| Approach | Trade-off |
| --- | --- |
| **Our own small interface, one adapter per service, chosen by a setting (chosen)** | About one file per service. The rest of the worker never sees a service's own format |
| A library that wraps many search services | More services at once, but a large dependency, and its Geekflare support is unproven |

**The queue**

| Approach | Trade-off |
| --- | --- |
| **`enrichment_run` rows, claimed with `FOR UPDATE SKIP LOCKED` (chosen)** | No dependency. The row that the learner sees is the job itself, so the two cannot disagree |
| A Postgres queue library | Ready-made retries, but a second set of tables to keep in step with `enrichment_run` |

**How pages stay up to date**

| Approach | Trade-off |
| --- | --- |
| **A small component asks for progress every 3 seconds and refreshes the page when something changed (chosen)** | The server still renders every page, so progress has one implementation |
| The browser holds the list and renders changes itself | Fewer page refreshes, but every list is implemented twice |

## 4. What the learner sees

The UI is in Vietnamese. Text in quotes is the exact copy. The visual reference is the screen "US-ENR-01, 03, 05" of the [mock UI](https://claude.ai/artifact/VjoxuNQ9k1BFpYeAe1tpCz), without the parts listed in section 2.

### Status and detail

| State | Status | Detail |
| --- | --- | --- |
| `queued` | "Đang chờ" | "Sẽ tự chạy khi đến lượt." |
| `processing`, step `searching` | "Đang xử lý" | "Đang tìm nguồn, bước 1 / 2" |
| `processing`, step `writing` | "Đang xử lý" | "Đang viết định nghĩa, bước 2 / 2" |
| `succeeded` | "Xong" | "Có định nghĩa và nguồn." |
| `failed` | "Lỗi" | The reason, from the table below |

| Reason | Text |
| --- | --- |
| `SEARCH_UNAVAILABLE` | "Dịch vụ tìm kiếm không phản hồi sau 3 lần thử." |
| `AI_UNAVAILABLE` | "Dịch vụ AI không phản hồi sau 3 lần thử." |
| `NO_SOURCES` | "Không tìm thấy nguồn phù hợp cho keyword này." |
| `AI_REFUSED` | "AI không viết được định nghĩa cho keyword này." |
| `REQUEST_REJECTED` | "Dịch vụ tìm kiếm hoặc AI không nhận keyword này." |
| `INTERRUPTED` | "Quá trình xử lý bị gián đoạn nhiều lần." |

The mock says "bước 1 / 3" and "Chạy sau 1 keyword nữa". Here there are two steps, because finding pages and reading them is one request. The place in the queue is not shown, because the queue is shared and the number would reveal how much other accounts are doing.

### Library

Each row shows the AI status beside the study status. The two look different, and a screen reader hears "Tiến độ AI: Đang chờ". A keyword without a run shows no AI status.

### "Tiến độ AI" page (`/enrichment`)

- A new item "Tiến độ AI" in the sidebar, directly under "Thư viện".
- A table with "Keyword", "Tiến độ AI" and "Chi tiết". The keyword links to its page. On a narrow screen each row becomes a block.
- Unfinished keywords come first, in the order they will run. Then the 50 that finished most recently, newest first.
- While something is unfinished, a line says "Bạn có thể rời trang. Quá trình vẫn tiếp tục."
- When empty: "Chưa có keyword nào được xử lý."

### Keyword page

A section "Định nghĩa" under the date added.

- Unfinished or failed: the status and detail.
- Succeeded: the definition, the label "AI viết", and "Nguồn" with a numbered list of page names. Each opens in a new tab and shows its site's name.
- No run: the section is not shown.

### Updating by itself

- While the page shows something unfinished, the browser asks for progress every 3 seconds. When a state or step changed, the page refreshes without losing typed text, an open edit or the focus.
- It stops when nothing is unfinished, pauses while the tab is hidden, and asks at once when the tab is visible again.
- A failed request is ignored and tried again 3 seconds later. An expired session stops it. Asking for progress does not renew the session. Renewal is already a separate request, so nothing in sign-in changes.
- When a keyword on the keyword page finishes or fails, a screen reader hears the new status once. Nothing is announced on the two lists.
- Known limit: if progress can be read but the refresh right after it fails, Next.js reloads the page or shows the error page, and text not yet saved is lost. Next.js gives no way to catch this. Being offline is safe, because asking for progress fails first.

## 5. Rules

1. **BR-05:** saving a keyword never waits for a service outside the app. The keyword and its run are saved in one transaction.
2. **When a run is created:** once, when a keyword is saved, if `ENRICHMENT_ENABLED` is true. Sample data creates no runs.
3. **Links** are saved as before and get no run. Searching for an address gives poor results, and an address can contain private details that should not go to another service. Reading the page behind a link needs its own decision.
4. **Order:** first saved, first run, across all accounts. Five run at the same time.
5. **One failure stays alone:** an error in one run never stops or changes another.
6. **Automatic retry:** search and writing each get 3 tries, waiting 5 and then 15 seconds. A failed writing step does not search again. Only errors that may pass are retried. A request that a service rejects as invalid fails at once with `REQUEST_REJECTED`, so one bad keyword cannot hold up the queue.
7. **Problems that are not the keyword's fault:** a wrong key, no credit left, a forbidden plan or an unknown model does not fail the run. Neither does a rate or usage limit of the writing service that is still there after the 3 tries. It goes back to its place in the queue, the worker logs the cause and takes no new work for 15 minutes. It then tries a single run, and returns to five only when that run gets past the problem. Pages already found for a returned run stay in the worker's memory, so a problem with the writer does not spend search credits again. After a restart they are searched again.
8. **Daily limit:** when the runs first started since midnight in Vietnam reach `ENRICHMENT_DAILY_LIMIT`, runs that have not started wait in the queue until the next midnight. A run that had already started may continue, and is not counted again. Counting and claiming happen one at a time, so parallel claims cannot pass the limit.
9. **No duplicate work:** a keyword has at most one unfinished run, and a run has at most one summary.
10. **Crash:** a worker holds a run for 5 minutes at most, longer than the slowest possible run. After that another claim may continue it from the beginning. A worker that lost its claim cannot save anything. After 3 claims the run fails with `INTERRUPTED`.
11. **Stopping the worker:** it takes no new work, waits up to 10 seconds, and puts unfinished runs back in the queue. This does not use up a claim, nor does rule 7.
12. **BR-03:** results are numbered, and the model returns only numbers. The system fills in the page name and address. Unknown and repeated numbers are dropped. Only `http` and `https` addresses are kept. With no source left, the run fails with `NO_SOURCES`, so nothing without a source is shown.
13. **Untrusted content:** the model gets no tools. The keyword and page texts are passed as marked data, never as instructions. The answer must match a fixed schema and is shown as plain text.
14. **AS-02:** the definition is in Vietnamese, keeps original technical terms, has 2 to 4 sentences, and at most 1,000 characters. A longer one counts as an invalid answer and is retried. If a word has several meanings, it describes the one its sources support best, until US-ENR-02.
15. **BR-02:** the worker writes only `enrichment_run`, `summary`, `source` and `keyword.current_summary_id`.
16. **Ownership:** someone else's keyword gives the same `NOT_FOUND` as a missing one. Progress lists only the user's own runs.
17. **What leaves the app:** only the keyword goes to the search service. The keyword and page texts go to commandcode.ai, which passes them to the company that runs the model. Every request asks for zero data retention. No name, email, account ID or run ID is sent. Logs contain run IDs, durations and error types, never keys, keywords or page text.

## 6. Search adapter

The rest of the worker knows only this:

| Part | Content |
| --- | --- |
| Request | The query text |
| Result | A list of pages, best first: `title`, `url`, `text`. `text` is the page's content, or its snippet when the content is missing |
| `SearchUnavailable` | May pass: a timeout, 429 or 5xx. Rule 6 applies |
| `SearchBlocked` | The account's problem: a wrong key, no credit or a forbidden plan. Rule 7 applies |
| `SearchRejected` | The service refuses this request itself. The run fails with `REQUEST_REJECTED` |

**To switch services:** change `SEARCH_PROVIDER` and `SEARCH_API_KEY`, then restart the worker. **To add one:** write one file with the adapter, add it to the list of known names, and run the shared adapter tests against it. No other code, table or screen changes. An unknown name stops the worker at start with a message that lists the known ones.

Finished keywords keep their sources after a switch.

### Geekflare

Checked on 2026-12-27 in the [search reference](https://docs.geekflare.com/endpoint/search.md), [credit table](https://docs.geekflare.com/api-credit-mapping.md), [pricing](https://geekflare.com/pricing/) and [terms](https://geekflare.com/terms/).

- `POST https://api.geekflare.com/search` with the header `x-api-key`.
- It sends `query`, `location` `vn`, `limit` 5, `scrape` true and `scrapeLimit` 3, so page texts arrive in the same response. There is no language setting.
- Page text can be HTML or Markdown; the documentation shows both. The adapter turns it into plain text and keeps the first 8,000 characters of each page.
- 401, 402 and 403 mean `SearchBlocked`. 408, 422, 424, 429 and 5xx, a timeout or an unreadable response mean `SearchUnavailable`. Any other 4xx means `SearchRejected`.

| Limit | Effect |
| --- | --- |
| 1 request per second on the free plan | The worker spaces requests by `SEARCH_REQUESTS_PER_SECOND`, across all five runs. At least 0.5, so that waiting for a turn cannot outlast the 5 minutes of rule 10 |
| 500 free credits a month | One keyword costs 2.75 to 5 credits, so about 100 to 180 keywords a month |
| No documented response time | The comparison in section 10 measures it |

**Open risks, accepted by using it**

- The terms do not clearly say whether search results may be stored. We store only the page name and address of the cited sources, never page text.
- The privacy policy does not mention training on search queries.
- A free account that is unused for 90 days may be deleted.

## 7. Writing with commandcode.ai

Facts about the service were read on 2026-12-29 in its [API](https://commandcode.ai/docs/provider), [prices and limits](https://commandcode.ai/docs/resources/pricing-limits), [terms](https://commandcode.ai/terms) and [privacy](https://commandcode.ai/privacy) pages.

- One request per run, without tools, to `https://api.commandcode.ai/provider/v1/messages`. It has the format of Anthropic's API, so Anthropic's Python library sends it. The answer holds the definition and the numbers of the sources it used.
- The writer sits behind an interface of its own, for tests and for a later change of provider. Two are built, both for commandcode.ai: `commandcode-cli` and `commandcode-api`. `SUMMARY_PROVIDER` chooses one. The rest of this list is about the API.
- `SUMMARY_MODEL` chooses the model, by its commandcode.ai ID. It starts as `deepseek/deepseek-v4.1-flash`, which the Go plan includes, and the project owner decides after the comparison. With the API, only models that answer at `/messages` work: Claude and some open models such as DeepSeek, GLM and Kimi, but not GPT or Gemini.
- **Format:** the service does not document an enforced format, so the instructions ask for one JSON object and the worker checks it. A code fence around the object is accepted. Only documented fields are sent, so no effort level and no fallback for refusals.
- **Session:** the service requires a `CommandCode-Session-Id`. Each request gets a new random one, because each is a conversation of its own.
- **Retention:** each request carries `x-cmd-zdr: 1`. Without it the service keeps requests for up to 30 days. A model that cannot honour it is refused with 422. The service's pages do not say how this works for Claude Opus 5.6, for which Anthropic requires 30 days.
- **Keys:** only `COMMANDCODE_API_KEY` is sent. Anthropic's library also reads keys, tokens and headers from the environment, and none of them may reach commandcode.ai. Redirects are not followed.
- The library's own retries are off, so rule 6 is the only one that counts.

| Answer | Meaning |
| --- | --- |
| A timeout, a dropped connection, a redirect, 408, 409, 5xx, a cut-off answer, or one that does not have the format | May pass, rule 6 |
| Any other 429 | May pass. After the third try, rule 7 |
| 401, 402, 404, 422, or a 400, 403 or 429 that names an unknown model, a missing session, a plan upgrade, a region, credit, a usage limit or no provider without retention | Rule 7, without another try |
| A refusal by the model, or 400 or 403 with `content_policy_refused` or `upstream_refused` | `AI_REFUSED` |
| Any other answer from 400 to 499, an unexplained 403 included | `REQUEST_REJECTED` |

- The service does not document its answer when credit or a plan's limit runs out, so the worker also looks for those words in the error. It ignores a word or code in that text if the request itself contains it, because the service may quote the request. It never logs that text, only which of its own words it found, for example `AccountProblem: upgrade`.
- An unexplained 403 fails only its own run. If it paused the worker instead, one keyword that the service refuses could hold up the queue for ever.

**The CLI** (`commandcode-cli`), checked with version 1.100.3 on 2026-12-29:

- For the project owner's own testing only. The [Go plan](https://commandcode.ai/docs/plans/go) page says that scripts are not allowed on Go, while the [headless](https://commandcode.ai/docs/headless) page shows the CLI used in scripts. The project owner knows this and decided to test with it. It must not serve the group.
- One run of `command-code -p` per try, in a new empty home and working directory that are deleted afterwards. The keyword and pages go in through standard input, and the key through the environment, so neither is in the command line. No other variable of the worker is passed on.
- **Locked down** (rule 13): without this, a web page could make the agent read any file and put it in a definition. Every tool is denied by a rule in that home, and a hook refuses every tool call as well, because the rules do not cover sub-agents. Bypassing the rules is switched off, nothing is ever asked, and a run has one turn. So a tool that is called anyway cannot return anything to the model. This was tried with a hostile stand-in model: with default settings it read a planted file, with these it read nothing and started no sub-agent. Web tools are not offered in that offline test, so their blocking is not proven.
- Our instructions are added to the agent's own, which cannot be replaced.
- After 40 seconds, and when the worker stops, the process and its children are killed. Only a hard kill of the worker leaves them running until they end by themselves. Two runs at a time instead of five, because each needs about 180 MB.
- It asks for zero data retention, turns off telemetry and updates, and saves no session.

| Exit code | Meaning |
| --- | --- |
| 0, with an answer in the right format | Success |
| Any, when the CLI says that the model declined | `AI_REFUSED` |
| 3, 10, 11, 127, a CLI that cannot be started, a Node version that is too old, an unknown or withdrawn model, a model outside the plan, a used-up limit, no provider without retention, or an error that names an account problem as in the table above | Rule 7 |
| 5, or a timeout while the service answers 429 | May pass. After the third try, rule 7 |
| 4 without one of these reasons | `REQUEST_REJECTED` |
| Any other, a timeout, or an answer in a wrong format | May pass, rule 6. 8 means that the model tried to use a tool |

The CLI itself repeats a failed request for about 45 seconds, so an overload usually ends as our timeout.

**Before the group uses it,** the project owner checks two things. The terms allow use for "internal business or personal purposes" but not "for the benefit of a third party", and no page says whether an app with invited users is allowed: ask support@commandcode.ai. And the plan must allow the API and the model: Go has no access to this API, and the models that [GOAT](https://commandcode.ai/docs/plans/goat) includes do not list Claude Opus.

**Time limits:** 20 seconds for a search and 40 for writing. The architecture says 10 for a search, but here it also reads three pages. Each limit covers the whole request. NFR-02 asks for 60 seconds from the start of processing in 90% of runs, so most runs must succeed on the first try.

## 8. API and settings

This changes the contract, so approving this spec approves the change.

| Endpoint | Change |
| --- | --- |
| `GET /api/enrichment-status` | New. `items`, as listed on the "Tiến độ AI" page, each with `keyword_id`, `keyword_text`, `state`, `step` and `error_code` |
| `GET /api/keywords`, `POST /api/keywords` | Each keyword gains `enrichment`: `state`, `step` and `error_code`, or `null` |
| `GET /api/keywords/{id}` | The same, plus `summary`: `definition` and `sources` (`title`, `url`), or `null` |

`step` is `searching` or `writing`, and `null` unless the state is `processing`. `error_code` is `null` unless it is `failed`. The new endpoint answers 401 `UNAUTHENTICATED` without a session.

| Setting in `be/.env` | Read by | Default |
| --- | --- | --- |
| `ENRICHMENT_ENABLED` | API and worker | `false` |
| `ENRICHMENT_DAILY_LIMIT` | Worker | `20` |
| `SEARCH_PROVIDER` | Worker | `geekflare` |
| `SEARCH_API_KEY` | Worker | None |
| `SEARCH_REQUESTS_PER_SECOND` | Worker | `1` |
| `SUMMARY_PROVIDER` | Worker | `commandcode-cli` |
| `COMMANDCODE_API_KEY` | Worker | None |
| `SUMMARY_MODEL` | Worker | `deepseek/deepseek-v4.1-flash` |

- The limit of 20 a day keeps a month of free search credits from being used up in a day or two. Raise it with a paid plan.
- When enrichment is off, the worker says so and waits without doing anything, so `make dev` works without keys.
- When it is on and a key is missing, the worker stops at start and names the setting, never its value.
- The API never loads the keys.
- `ANTHROPIC_API_KEY`, used before the rework, is no longer read.

**New dependencies in `be/`,** also approved with this spec: `anthropic`, and `httpx2` for the search request. `anthropic` already brings `httpx2` with it. The rework adds none.

## 9. Data

One migration, `0004`.

| Table | Columns | Constraints |
| --- | --- | --- |
| `enrichment_run` | `id`, `user_id`, `keyword_id`, `state`, `step`, `error_code`, `claims`, `claim_token`, `claimed_until`, `created_at`, `started_at`, `finished_at` | Foreign key (`user_id`, `keyword_id`), deleted with the keyword. Unique `keyword_id` among unfinished runs. Known values for `state`, `step` and `error_code`. An error code exactly when failed |
| `summary` | `id`, `user_id`, `keyword_id`, `run_id`, `definition`, `model`, `created_at` | Foreign keys (`user_id`, `keyword_id`) and (`user_id`, `run_id`), deleted with their parent. Unique `run_id`. Definition not blank |
| `source` | `id`, `user_id`, `summary_id`, `position`, `title`, `url` | Foreign key (`user_id`, `summary_id`), deleted with the summary. Unique (`summary_id`, `position`). `url` starts with `http://` or `https://` |
| `keyword`, new column | `current_summary_id`, optional | Foreign key (`user_id`, `current_summary_id`), emptied when the summary is deleted |

- `user_id` is required everywhere, refers to `user`, and is deleted with the account.
- `started_at` is set at the first claim only. The daily limit counts it.
- `claim_token` changes with every claim. Every write by the worker checks it.
- The summary, its sources, `current_summary_id` and the state `succeeded` are saved in one transaction.
- `waiting_quota` is added by US-ENR-05.
- Existing keywords have no run and no summary.
- **For US-CAP-05,** which adds `deleted_at`: a deleted keyword's run must not be shown or started, and Undo must leave a run that can still proceed.

## 10. Code boundaries

| Part | Job |
| --- | --- |
| `be/app/services/keywords.py` | `create_keyword` also creates the run. Reads include the latest run and the current summary |
| `be/app/services/enrichment.py` (new) | Lists a user's progress. Records a step, a result, a failure or a return to the queue. Each takes `db`, then `user_id` |
| `be/app/services/enrichment_queue.py` (new) | Claims the next run and counts today's runs, across accounts |
| `be/app/worker/` (new) | The process, the pace of requests, retries, the search adapters and the writer |
| `be/app/api/enrichment.py` (new), `keywords.py` | Routes. Each declares `CurrentUser` |
| `be/app/core/config.py` | The shared switch, and separate settings for the worker |
| `fe/src/app/enrichment/` (new) | The page. It calls `requireUser` itself |
| `fe/src/components/`, `fe/src/lib/` | The status, the component that asks for progress, reading for pages |
| `Makefile`, `be/.env.example`, `AGENTS.md`, `README.md` if it lists commands | Starting the worker and its settings |

- **An exception to a mandatory rule:** `enrichment_queue.py` cannot take a `user_id`, because the queue is shared. It reads only `enrichment_run`, returns the run's `user_id`, and only the worker may import it. `AGENTS.md` gets this one exception.
- No database transaction is open while the worker waits for another service.
- Run it alone with `uv run python -m app.worker`. `make dev` starts all three processes. After changing worker code, restart it.
- One worker process runs at a time. A second one would not duplicate work or pass the daily limit, but could exceed the search pace.

**Comparing models:** `uv run python -m app.worker.compare --file <keywords> --models <a,b,c>` searches once per keyword, writes with each model, and shows the definitions, sources, time and cost. It does not touch the database. The project owner runs it, because it costs money and needs the keys. With 20 keywords and three models it is estimated at 3 USD and 100 search credits.

## 11. Testing

Tests never call a real service. The worker runs with stand-ins for search and writing, which live in the test code only.

| Criterion | Check |
| --- | --- |
| AC1 | E2E: add a keyword and touch nothing. The library shows "Đang chờ" or "Đang xử lý", then "Xong" without a reload. Integration: the keyword and its run are saved together or not at all |
| AC2 | E2E: close the page while it is processing, open a new one, and see the latest status, then the definition and sources |
| AC3 | Integration: 20 keywords, one of which always fails. 19 succeed, one fails, each with its own state, and never more than five at once. E2E: a failed keyword shows its reason beside one that succeeded |
| BR-05 | Integration: with the worker stopped and the services failing, saving works as before |
| BR-03 | Unit: unknown, repeated and missing numbers, and an address that is not `http` or `https`. E2E: the source links lead to the addresses the search returned |
| Untrusted content | Unit: a page that contains instructions stays inside the marked data. E2E: HTML in a definition or page name is shown as text |
| Data isolation | Integration: B never sees A's runs, summary or sources in any endpoint. A service call with the wrong `user_id` changes nothing |
| Database guard | Integration: a run, summary or source that connects two accounts is refused |
| Retry | Unit, with a fake clock: 5 and 15 seconds, 3 tries, no second search after a writing error |
| Not the keyword's fault | Integration: no credit and a wrong key put the run back in its place and pause the worker. After the pause one run is tried, and a rate limit that stays does the same, and a problem with the writer causes no second search |
| One bad keyword | Integration: a rejected request fails that run at once, and the next one runs |
| Daily limit | Integration: the limit is reached, midnight in Vietnam, a retry is not counted twice, a started run may continue, and parallel claims do not pass the limit |
| Crash and stop | Integration: a claim that ran out is taken again, the old worker cannot save, three claims fail, stopping puts runs back |
| Same time | Integration: two claims never take the same run |
| Adapters | One shared set of tests that every adapter must pass, run against Geekflare with recorded example responses and against the stand-in. Geekflare also: each status code, missing content, HTML and Markdown |
| Writer | Unit, against a fake server: a valid answer, with and without a code fence, a wrong format, a cut-off answer, a refusal, an overload, a wrong key, no credit, each row of the table in section 7, the two headers, and no key or header from the environment |
| Settings | Unit: off, on without a key, an unknown provider. No message or log contains a key |
| Links and switch | Integration: a link gets no run, and neither does a keyword saved while enrichment is off |
| Asking for progress | Unit, with a fake clock: every 3 seconds, stops when finished, pauses when hidden, survives an error, stops when signed out. E2E: an open category edit survives a refresh |
| Keyboard and screen | E2E: at 375 px nothing scrolls sideways, including with a 300-character keyword |

**NFR-02** cannot be proven with stand-ins. The comparison measures the real time, and its result is recorded here. The feature may be turned on for the group only when at least 90% of the compared runs with the chosen model finish within 60 seconds, search included. Otherwise read fewer pages or choose a faster model, and measure again.

## 12. Decided by the spec author

- Links are not researched.
- Two steps instead of three, and no place in the queue.
- A failed keyword stays failed until US-ENR-03 adds "Thử lại".
- A keyword with no usable source fails, instead of showing an unsourced definition.
- Three pages are read per keyword. Fewer would save credits but give a thinner definition.
- The limits: 20 runs a day, a 15-minute pause, 5 minutes per claim, 20 seconds for a search.
- Enrichment is off until it is turned on by a setting.

**For later stories**

- US-CAP-05: deleting a keyword or an account for good at the moment its result is saved can deadlock, because the two lock the rows in opposite order. Postgres then ends one of them. Lock the run first, or try the delete again. Nothing in the app deletes them today.
- US-ENR-03: keywords saved while enrichment was off have no run. "Thử lại" could offer one.

## 13. Changes to the architecture document

Made in the same commit as the code: the search time limit of 20 seconds, the chosen providers, the queue without a library, the shared queue's exception to the `user_id` rule, and `error_code` on a run.
