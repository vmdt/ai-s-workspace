# Quickly Add a Keyword Implementation Plan

**Tracking ID:** quick-add-keyword

> **For agentic workers:** execute this plan with the `fable-opus-orchestrator` skill. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A learner adds a keyword from any signed-in page through a dialog, without leaving the page and without ever losing the typed text.

**Architecture:** `POST /api/keywords` calls one new service function, which owns the text rules. One migration adds `study_status`. In the frontend, a client component in the shared shell holds the button, the native `<dialog>` and the confirmation; the request itself lives in a small module without React, so it can be unit tested.

**Tech Stack:** Python 3.14, FastAPI, SQLAlchemy 2, Alembic, Postgres 18; Next.js 16.5, React 19, Tailwind CSS 4, `openapi-fetch`; Pytest, Vitest, Playwright.

**Spec:** [docs/specs/2026-12-26-quick-add-keyword.md](../specs/2026-12-26-quick-add-keyword.md), approved 2026-12-26. It holds the exact UI copy (section 4) and the rules (section 5); briefs quote them verbatim.

**Status:** finished on 2026-12-27, on the branch and not merged. The project owner approved the plan that day, then added links (Task 1b and the parts marked **Links**) and accepted the prototype.

## Global Constraints

- No new dependency. The dialog is the browser's own `<dialog>`.
- UI text is Vietnamese, exists only in `fe/`, and matches spec section 4 exactly. The status label is `New`, in English.
- Text is 1 to 300 Unicode code points after trimming, or 1 to 2,048 for a link.
- **Links:** trimmed text is a link when it starts with `http://` or `https://` in any letter case, has something after that, and contains no whitespace. The backend and the frontend each have one function for this; the API does not say which it is.
- The request times out after 10 seconds.
- `create_keyword` takes `db`, then `user_id`, and ends its transaction on every path. The API takes `user_id` only from the session.
- Never edit migration `0001`, `be/openapi.json` or `fe/src/lib/api/schema.d.ts` by hand. The last two change only through `make api-types`.
- Out of scope: duplicates, several keywords at once, editing, deleting, changing the status, showing it on the detail page, AI, a keyboard shortcut.
- One commit per task on `feat/quick-add-keyword`, with explicit paths and the attribution line the session requires. No push, no merge.

## Review Focus

Cases the spec implies but does not list. Each has a test in Task 3.

- Add a keyword on a detail page, then press the browser's Back button: the library shows the new keyword, not an old copy.
- Press Esc twice while saving: the dialog stays open. Chrome lets a second Esc through even when the `cancel` event is prevented.
- Type while saving: the field does not change, so the text on screen is the text that was sent.
- Close the confirmation with the keyboard: focus moves to "Thêm keyword" instead of getting lost.
- Something other than our API answers 200, such as a Wi-Fi sign-in page: this counts as not saved.

## File Structure

| Path | Change | Job |
| --- | --- | --- |
| `be/migrations/versions/0002_keyword_study_status.py` | Create | Adds the column and its check |
| `be/app/db/models.py` | Modify | `Keyword.study_status` |
| `be/app/services/keywords.py` | Modify | `create_keyword`, text rules, status in every read |
| `be/app/api/keywords.py` | Modify | `POST /api/keywords`, status in every answer |
| `be/openapi.json`, `fe/src/lib/api/schema.d.ts` | Generate | The contract |
| `docs/design/quick-add-keyword/code.html` | Create | UI prototype |
| `fe/src/lib/is-link.ts` | Create | **Links:** `isLink` |
| `fe/src/app/keywords/[id]/page.tsx` | Modify | **Links:** "Mở liên kết" |
| `fe/src/lib/keywords.ts` | Modify | `studyStatus` on `Keyword` |
| `fe/src/lib/add-keyword.ts` | Create | Browser-side text check and request |
| `fe/src/components/add-keyword.tsx` | Create | Button, dialog, confirmation |
| `fe/src/components/workspace-shell.tsx` | Modify | Shows `<AddKeyword />` above the menu |
| `fe/src/app/library/page.tsx` | Modify | Status label in each row |

| Task | Depends on | Agents |
| --- | --- | --- |
| 1. Backend and contract | | `opus-medium` writes, `sonnet-high` tests, `opus-medium` reviews |
| 1b. Links in the backend | 1 | `opus-medium` writes, `sonnet-high` tests, `opus-medium` reviews |
| 2. UI prototype | | `opus-medium`; **the project owner accepts it** |
| 3. Frontend | 1b, 2 | `sonnet-high` writes, a second `sonnet-high` tests, `sonnet-high` reviews |
| 4. Measurement, final review and check | 3 | `sonnet-high`, `opus-medium`, `haiku-xhigh` |

Tasks 1 and 2 run at the same time: they share no files.

---

### Task 1: Backend and contract

**Files:**
- Create: `be/migrations/versions/0002_keyword_study_status.py`
- Modify: `be/app/db/models.py`, `be/app/services/keywords.py`, `be/app/api/keywords.py`
- Generate: `be/openapi.json`, `fe/src/lib/api/schema.d.ts`
- Test: `be/tests/integration/{test_keywords,test_schema,test_app}.py`

**Interfaces (produces):**
- In `app/services/keywords.py`:
  - `StudyStatus = Literal["new", "learning", "mastered"]`
  - `MAX_TEXT_LENGTH = 300`
  - `class InvalidKeywordText(ValueError)`
  - `Keyword` gains a last field `study_status: StudyStatus`
  - `create_keyword(db: Session, user_id: uuid.UUID, text: str) -> Keyword`
- `POST /api/keywords`, body `{"text": string}`, answers 201 with `KeywordResponse`. `KeywordResponse` gains `study_status`, so both GET endpoints do too.

**Decisions:**
- Column: `study_status: Mapped[str]`, server default `new`. `Mapped[StudyStatus]` would make SQLAlchemy create an enum type. One private helper turns a row into a `Keyword` for all three functions, and holds the only `cast`.
- Check constraint `study_status_known`, named `ck_keyword_study_status_known` in the database: `study_status in ('new', 'learning', 'mastered')`.
- Migration `0002`, `down_revision = "0001"`. The downgrade drops the constraint and the column.
- `create_keyword` checks before any query, in this order: `text.strip()`; empty; more than 300 code points (`len`); contains `\x00`; cannot be encoded as UTF-8. Each raises `InvalidKeywordText`. Then one `insert(...).returning(...)` and `db.commit()`, like `create_account`. The database sets ID, status and time.
- The route function is `add_keyword`, with `status_code=201` and a request model `AddKeywordRequest(text: str)`. It turns `InvalidKeywordText` into `ApiError(422, "INVALID_INPUT", "text")`. It documents 401, 403, 413 and 422 the way `sign_in` documents its errors.
- The Origin check, body limit and `no-store` are middleware and already cover the new route.

- [x] **Step 1:** Write the code above and run `make api-types`. In `be/`: `uv run ruff check && uv run ruff format --check && uv run mypy`. In `fe/`: `npm run typecheck`. Expected: all pass, and the diff of both generated files shows only the new endpoint, its request model and `study_status`.
- [x] **Step 2:** Update the existing assertions that list a keyword's exact fields, in `test_keywords.py` near lines 67, 99, 167 and 194. They now include `study_status`, equal to `"new"`. Change nothing else in those tests.
- [x] **Step 3:** Add tests to `test_keywords.py`, through the API unless noted:

| Test | Asserts |
| --- | --- |
| `test_adding_a_keyword` | `"spaced repetition"` gives 201 with exactly `id`, `text`, `created_at`, `study_status == "new"`. It is first in the list, and `GET` by its ID returns the same body |
| `test_only_the_ends_are_trimmed` | `"  Học  Máy \n"` is stored as `"Học  Máy"` |
| `test_text_at_the_limit_is_kept` | 300 × `"a"`, 300 × `"😀"`, and 300 × `"ạ"` with 2 spaces on each side: 201, text unchanged after trimming |
| `test_refused_text` | `""`, `"   "`, `"\u00a0\u3000"`, 301 × `"a"`, 301 × `"😀"`, `"a\u0000b"`, `"a\ud800b"` (sent as JSON escapes): 422 `INVALID_INPUT`, field `text`. A missing `text`, `null` and a number: the same. The table stays empty |
| `test_the_same_text_twice_makes_two_keywords` | Two 201 answers with different IDs |
| `test_an_added_keyword_stays_private` | A adds one: B's list does not have it, and B gets 404 for its ID |
| `test_the_owner_comes_from_the_session` | A sends `user_id` of B: 201, the keyword is in A's list and not in B's |
| `test_adding_needs_a_session` | 401 `UNAUTHENTICATED`, and nothing is created |
| `test_adding_needs_our_origin` | Signed in, `Origin: https://evil.test`: 403 `FORBIDDEN_ORIGIN`, and nothing is created |
| `test_create_keyword_ends_its_transaction` | Service: `db.in_transaction()` is false after a success and after a refusal |

- [x] **Step 4:** In `test_schema.py` add two tests. `test_an_unknown_study_status_is_refused` follows the existing blank-text test. `test_existing_keywords_become_new` downgrades to `0001`, inserts a user and a keyword with plain SQL, upgrades to `head`, and expects `study_status = 'new'`; a `finally` always upgrades to `head`, and no transaction is open while Alembic runs. In `test_app.py` add `POST /api/keywords`, signed in, 201, to the rows of `test_an_answer_is_never_stored`.
- [x] **Step 5:** Run `uv run pytest tests/integration/test_keywords.py tests/integration/test_schema.py tests/integration/test_app.py`. Expected: all pass.
- [x] **Step 6:** Review the diff, fix serious findings, then commit: `feat: add keywords through the API with a study status`.

---

### Task 1b: Links in the backend

**Files:**
- Modify: `be/app/services/keywords.py`
- Test: `be/tests/integration/test_keywords.py`

**Decisions:**
- `MAX_LINK_LENGTH = 2048` beside `MAX_TEXT_LENGTH`, and a private `_is_link(text: str) -> bool` for the rule in Global Constraints. `_checked_text` picks the limit after trimming. Nothing else changes: no column, no migration, no contract change.

- [x] **Step 1:** Write the code. In `be/`: `uv run ruff check && uv run ruff format --check && uv run mypy`. Expected: all pass.
- [x] **Step 2:** Tests through the API. `test_a_link_may_be_longer`: a 2,048-character `https://` link, and one starting with `HTTP://`, give 201 with the text unchanged. Add to the refused bodies: a 2,049-character link, a 301-character text that starts with a link and has a space, and 301 characters that start with `ftp://`.
- [x] **Step 3:** Run `uv run pytest tests/integration/test_keywords.py`. Expected: all pass.
- [x] **Step 4:** Review, fix serious findings, then commit: `feat: accept links up to 2048 characters`.

---

### Task 2: UI prototype

**Files:**
- Create: `docs/design/quick-add-keyword/code.html`

One file that opens in a browser, with its CSS and JavaScript inside. It copies the tokens it needs from the `@theme` block in `fe/src/app/globals.css` into one `:root` block and has no other colour literals. It reuses the look of the current shell, library row, sign-in field, primary button and notice box. The visual reference is the screen "US-CAP-02, 04" of the [mock UI](https://claude.ai/artifact/VjoxuNQ9k1BFpYeAe1tpCz), without the duplicate warning and the AI run count.

- [x] **Step 1:** Build it so the real interaction works, with a small switcher outside the design for these states:
  - Page: library and keyword detail, each at desktop width and 375 px
  - Dialog: empty, typed, "Đang thêm…", and all five errors from spec section 4, including the "Đăng nhập lại" link
  - Confirmation: in the library without the link, on the detail page with "Xem trong thư viện", and with a 300-character keyword
  - Library row with the `New` label, beside a long keyword
  - **Links:** a link in the library, on its own page and in the confirmation, a typed link, and the error for a link that is too long
- [x] **Step 2:** The root checks it against spec section 4 and the token rule: exact copy, the confirmation covers neither the sidebar button nor the dialog at both widths, and nothing scrolls sideways at 375 px.
- [x] **Step 3:** The project owner opens it and accepts it. **No UI code before this.**
- [x] **Step 4:** Commit: `docs: add the quick add keyword prototype`.

---

### Task 3: Frontend

**Files:**
- Create: `fe/src/lib/add-keyword.ts`, `fe/src/components/add-keyword.tsx`
- Modify: `fe/src/lib/keywords.ts`, `fe/src/components/workspace-shell.tsx`, `fe/src/app/library/page.tsx`, `fe/src/app/keywords/[id]/page.tsx`
- Create for **Links**: `fe/src/lib/is-link.ts`
- Test: `fe/tests/unit/add-keyword.test.ts`, `fe/tests/unit/session-and-keywords.test.ts`, `fe/tests/e2e/add-keyword.spec.ts`, `fe/tests/e2e/fixtures.ts`

**Interfaces:**
- Consumes: the generated types from Task 1; `api` from `@/lib/api/browser`; `signInPath(returnTo)` from `@/lib/return-path`.
- Produces:
  - `Keyword` in `lib/keywords.ts` gains `studyStatus: components["schemas"]["KeywordResponse"]["study_status"]`
  - In `lib/add-keyword.ts`:
    - `type AddKeywordProblem = "empty" | "too-long" | "link-too-long" | "signed-out" | "refused" | "not-saved"`
    - `findTextProblem(text: string): "empty" | "too-long" | "link-too-long" | null`
    - `addKeyword(text: string): Promise<{ text: string } | { problem: AddKeywordProblem }>`, which never throws
  - `AddKeyword()`, a client component without props
  - `isLink(text: string): boolean` in `lib/is-link.ts`, used by the text check, the library and the detail page

**Decisions for `lib/add-keyword.ts`:**
- `findTextProblem` trims, then counts code points with `[...trimmed].length`. `addKeyword` calls it first and sends nothing when it finds a problem.
- The request sends the text as typed, with `signal: AbortSignal.timeout(10_000)`. The server does the trimming, and the returned `text` is the server's.
- Only status 201 with a body is a success. 401 is `signed-out`. Code `INVALID_INPUT` is `refused`. Everything else is `not-saved`: other statuses, a non-JSON body, a network error, a timeout.

**Decisions for `AddKeyword`:**
- The messages are one `Record<AddKeywordProblem, string>` in the component, with the copy from spec section 4.
- The sidebar button is disabled until JavaScript runs, using the `useSyncExternalStore` pattern in `sign-in-form.tsx`, so no early click is lost.
- `showModal()` opens the dialog, which has `aria-labelledby` pointing at its heading. Tailwind resets the dialog's margin, so it needs `m-auto`. The backdrop uses the `ink` token with opacity.
- Saving happens in the form's `submit` event, never in a key handler, so Enter that finishes a Vietnamese input method's composition does not save.
- A ref, not only state, blocks a second submit before React renders again. While saving, the field is `readOnly`, not `disabled`, so it keeps the focus; "Đóng" is disabled; and both `keydown` for Escape and `cancel` are prevented.
- If a browser closes the dialog during saving anyway, the text is kept, and a failed save opens the dialog again.
- The field has no `maxLength`, because the text must not be cut. The error is a `role="alert"` paragraph tied to the field with `aria-describedby`, as in the sign-in form. After an error the focus returns to the field.
- "Đăng nhập lại" is a plain link to `signInPath(pathname)` with `target="_blank"`.
- After success: close the dialog, show the confirmation, call `router.refresh()`. It runs on every page, so that the library is not served from the client cache later.
- The `role="status"` element is always in the page and only its content changes, otherwise some screen readers miss it. Its content gets a new `key` for each added keyword, so adding the same text twice is announced twice. `usePathname()` decides whether the link shows.
- The dialog's `close` event clears the text and the error and focuses the sidebar button. So does "Đóng" on the confirmation, for the focus.

**Decision for the library:** the label is a sibling of the row's link, not inside it, because existing tests compare the link's exact text. The page holds a `Record` of labels: `New`, `Learning`, `Mastered`. Only the first can appear until US-ORG-05.

**Decisions for links:** in the library, a link's text is on one line with an ellipsis and has a `title`; the row's target does not change. On the detail page, `isLink(keyword.text)` adds an `<a>` "Mở liên kết" with the text as `href`, `target="_blank"` and `rel="noopener noreferrer"`, and clamps the heading to three lines. `isLink` is the only gate for that `href`, which is what keeps `javascript:` out.

- [x] **Step 1:** Write the code against the accepted prototype. Run `npm run typecheck && npm run lint` in `fe/`. Expected: both pass.
- [x] **Step 2:** Unit tests in `add-keyword.test.ts`, with `@/lib/api/browser` replaced by a client that points at a local HTTP server, as in `session-and-keywords.test.ts`:
  - `findTextProblem`: `""` and `" \u00a0 "` are `empty`; 300 × `"😀"` and `"  " + 300 × "a"` are `null`; 301 × `"a"` is `too-long`; a link of 2,048 characters is `null` and one of 2,049 is `link-too-long`; 301 characters with a space after a link is `too-long`
  - `isLink`: true for `https://a.vn` and `HTTP://a.vn`; false for `a.vn`, `ftp://a.vn`, `https://`, `https://a.vn ghi chú` and `javascript:alert(1)//https://a.vn`
  - `addKeyword`: 201 gives the server's text; empty text sends no request; 401 gives `signed-out`; 422 `INVALID_INPUT` gives `refused`; 403, 500, a plain-text 500, 200 with HTML and a closed connection each give `not-saved`
  - The timeout: `AbortSignal.timeout` is called with `10_000`, and an aborted request gives `not-saved`
  - In `session-and-keywords.test.ts`, the exact keyword object gains `studyStatus: "new"`
- [x] **Step 3:** Add a worker-scoped `accountWriter` to `fixtures.ts` with one keyword, "Có sẵn". The other accounts have tests that compare whole lists, so nothing may be added to them. Tests use a text of their own and check the first row, not the whole list.
- [x] **Step 4:** Browser tests in `add-keyword.spec.ts`:

| Test | Asserts |
| --- | --- |
| AC1: Enter adds a keyword to the top of the library | First row has the text, `New` and today's date in Vietnam, without `page.reload()`. The confirmation has the exact copy and no library link |
| AC1: adding from a keyword's page | The URL does not change; "Xem trong thư viện" leads to the library with the keyword first |
| Back shows the new keyword | Library, open a keyword, add, `page.goBack()`: the new keyword is first |
| AC2: only spaces | "Nhập keyword hoặc liên kết.", focus in the field, no request sent |
| Too long | 301 characters: the exact message, and the field still holds all 301 |
| AC3: a failed save keeps the text | The request is aborted: exact message, text and focus kept. The next try succeeds and one row has the text |
| Refused text | A 422 `INVALID_INPUT` answer: exact message, text kept |
| Expired session | Cookies cleared: message and link; signing in in the new tab, then saving in the first one works |
| Enter twice | One request, one new row |
| While saving | The answer is held back: the button reads "Đang thêm…" and is disabled, typing changes nothing, Esc twice leaves the dialog open |
| Closing | Esc and "Đóng" each close it and focus the button; it opens empty again. A click on the backdrop leaves it open with its text |
| Keyboard alone | Tab to the button, open, type, save, close the confirmation. Focus ends on "Thêm keyword". Tab never leaves the open dialog for the page behind it |
| A link | Added from the library, it is first, on one line, with `New`. Its page has "Mở liên kết" with the exact address, `_blank` and `noopener`. A `javascript:` text has no such link |
| Phone, 375 px | With an error and with a 300-character confirmation, and with a 2,048-character link in the library, in the confirmation and on its page: `scrollWidth` equals `clientWidth`, and the confirmation does not overlap "Thêm keyword" |

- [x] **Step 5:** Run `npm test`, then `npm run test:e2e -- tests/e2e/add-keyword.spec.ts tests/e2e/workspace.spec.ts`. Expected: all pass. If the Back test fails, stop and report it: how to refresh the client cache is then a decision for the root.
- [x] **Step 6:** Review the diff against the brief and the prototype, fix serious findings, then commit: `feat: add keywords from any page`.

---

### Task 4: Measurement, final review and check

- [x] **Step 1:** Measure NFR-01 with a temporary spec, `fe/tests/e2e/nfr-01.spec.ts`. The browser tests already use a production build. Emulate Chrome's "Fast 4G" over CDP: 165 ms latency, 1,012,500 bytes/s down, 168,750 bytes/s up. Add 20 keywords in the library and time each from Enter until its row is visible. Expected: at least 19 within 1,000 ms. Write the median, the slowest and the count into this plan, then delete the file.
  **Result, 2026-12-27:** 20 of 20 within 1,000 ms, median 369 ms, slowest 386 ms. A second run gave 20 of 20, 368.5 ms and 385 ms. The server and the database ran on the same machine and the library had at most 21 rows, so measure again after deployment, as the spec says.
- [x] **Step 2:** `opus-medium` reviews the whole branch against the spec, this plan and `REVIEW.md`. Fix every Critical and Important finding, in two rounds at most.
- [x] **Step 3:** `haiku-xhigh` runs `make check` once on the final code. Expected: exit status 0.
  **Result, 2026-12-27:** exit 0, with 274 backend, 82 unit and 42 browser tests. An earlier run failed one sign-in rate limit test (`test_addresses_of_one_caller_share_a_limit`), which needs six attempts within a real minute. The Mac slept for 18 minutes during that run, which is the likely cause. The test passed alone and in the full rerun.
- [x] **Step 4:** Tick the finished steps, set the status lines of the spec and this plan, record `done` in the tracker with the result of `make check`, and commit: `docs: record the quick add keyword results`.
- [ ] **Step 5:** Report to the project owner and ask how to integrate the branch. An existing development database needs `make db` once, for the new column.

## Decided by the plan author

- Labels `Learning` and `Mastered` for the two statuses nobody can set yet. US-ORG-05 may change them.
- The numbers that stand for "4G" in the NFR-01 measurement.
- The field is read-only while saving. The spec does not say.
