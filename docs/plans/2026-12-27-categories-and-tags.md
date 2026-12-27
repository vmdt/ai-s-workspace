# Categories and Tags Implementation Plan

**Tracking ID:** categories-and-tags

> **For agentic workers:** execute this plan with the `fable-opus-orchestrator` skill. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A learner creates, renames and deletes categories and tags, gives each keyword one category and any number of tags, and never loses a keyword by doing so.

**Architecture:** Three new tables and two new keyword columns, tied together by foreign keys that include `user_id`. New service modules own the rules, and thin routes expose them. In the frontend, server components read the data; small client components send changes through one shared request module and then refresh the page.

**Tech Stack:** Python 3.14, FastAPI, SQLAlchemy 2.1, Alembic, Postgres 18; Next.js 16.5, React 19, Tailwind CSS 4, `openapi-fetch`; Pytest, Vitest, Playwright.

**Spec:** [docs/specs/2026-12-27-categories-and-tags.md](../specs/2026-12-27-categories-and-tags.md), approved 2026-12-27. It holds the exact UI copy (section 5), the rules (6), the API (7) and the data (8). Briefs quote them verbatim.

**Status:** finished on 2026-12-27; `make check` passed on a5e8b2d. Not pushed or merged. Plan and UI prototype approved by the project owner the same day. Quick add keyword is finished and merged into `main` (PR #2), so its waiting conditions below are met; `main` is merged into this branch before Task 1.

## Global Constraints

- No new dependency.
- UI text is Vietnamese, exists only in `fe/`, and matches spec section 5 exactly.
- Names are 1 to 50 Unicode code points after trimming. A browser request times out after 10 seconds.
- Every service function takes `db`, then `user_id`, and ends its transaction on every path. The API takes `user_id` only from the session.
- Someone else's item, a missing item and a malformed ID give the same `NOT_FOUND`.
- Never edit migrations `0001` or `0002`, `be/openapi.json` or `fe/src/lib/api/schema.d.ts` by hand. The last two change only through `make api-types`.
- Every page calls `requireUser` itself, before reading data.
- One commit per task on `feat/categories-and-tags`, with explicit paths and the attribution line the session requires. No push, no merge.

## Working beside quick add keyword

This branch starts at `28cbe34`, which holds the quick add backend and migration `0002`. That thread keeps working in the main checkout, and both checkouts use the same Postgres container.

- **Tests.** The test setup upgrades `ai_study_test` and `ai_study_e2e` but never recreates them. Once this branch has moved them to `0003`, the other checkout stops with "Can't locate revision". So no database test, E2E test or `make check` runs here until the quick add thread has finished its own final check.
- **Development database.** Do not run `make db` from this worktree before the merge, for the same reason. Migration `0003` is written by hand, because autogenerate needs that database.
- **Shared files.** Task 3 starts only after the finished quick add branch has been merged into this one. It changes `workspace-shell.tsx`, `lib/keywords.ts` and `fixtures.ts`, which both stories edit.
- **Links as keywords.** The quick add thread is changing its spec so that a keyword can also be a link of up to 2,048 characters, shortened to one line in the library. The category page shows a keyword the same way, by reusing what that thread builds.

## Review Focus

Cases the spec implies but does not list. Each has a test in the task named.

- Two tabs: assign a category in one while the other deletes it. The answer is "not found", never a server error (Task 1).
- Rename to a name that differs only in how its Vietnamese letters are encoded: this counts as the same name (Task 1).
- Choose "Chưa phân loại" by hand, compared with losing the category through a deletion: the origin differs (Task 1).
- Press Enter twice quickly in "Tạo category": one category, and no duplicate error for the learner's own request (Task 3).
- Delete the category whose page was open before, then press the browser's Back button: a clear "not found" page, not an old copy (Task 3).

## File Structure

| Path | Change | Job |
| --- | --- | --- |
| `be/migrations/versions/0003_categories_and_tags.py` | Create | Tables, columns, constraints, indexes |
| `be/app/db/models.py` | Modify | `Category`, `Tag`, `KeywordTag`, two `Keyword` columns |
| `be/app/services/values.py` | Create | `parse_id` and `is_storable`, moved out of `keywords.py` |
| `be/app/services/names.py` | Create | Name rules, shared by categories and tags |
| `be/app/services/categories.py`, `tags.py` | Create | List, create, rename, delete; one category with its keywords |
| `be/app/services/keyword_labels.py` | Create | Set the category, add and remove a tag |
| `be/app/services/keywords.py` | Modify | `get_keyword` returns category and tags |
| `be/app/api/names.py` | Create | Request model and error mapping, shared by both routers |
| `be/app/api/categories.py`, `tags.py` | Create | Routes |
| `be/app/api/keywords.py`, `be/app/main.py` | Modify | Label routes, fuller single answer; register routers |
| `be/openapi.json`, `fe/src/lib/api/schema.d.ts` | Generate | The contract |
| `docs/design/categories-and-tags/code.html` | Create | UI prototype |
| `fe/src/lib/labels.ts` | Create | Server-side reads of categories and tags |
| `fe/src/lib/label-requests.ts` | Create | Browser-side name check and requests |
| `fe/src/lib/keywords.ts` | Modify | `getKeyword` returns category and tags |
| `fe/src/app/categories/page.tsx`, `label-list.tsx` | Create | Management page and its interactive list |
| `fe/src/app/categories/[id]/page.tsx`, `not-found.tsx` | Create | One category |
| `fe/src/app/keywords/[id]/page.tsx`, `keyword-labels.tsx` | Modify, create | Category and tag sections |
| `fe/src/components/keyword-link.tsx`, `fe/src/app/library/page.tsx` | Create, modify | A keyword's link in a list, shared by the library and the category page |
| `fe/src/components/label-controls.ts`, `label-error.tsx` | Create | Saving, focus and button styles; the error box. Shared by the management page and the keyword page |
| `fe/src/components/workspace-shell.tsx`, `not-found-message.tsx` | Modify | Menu item; an optional link target |
| `fe/src/app/globals.css` | Modify | One new colour token |

| Task | Depends on | Agents |
| --- | --- | --- |
| 1. Schema, services and API | Plan approval. Its tests also wait for the quick add final check | `opus-medium` writes, `sonnet-high` tests, `opus-medium` reviews |
| 2. UI prototype | | `opus-medium`; **the project owner accepts it** |
| 3. Frontend | 1, 2, quick add merged into this branch | `sonnet-high` writes, a second `sonnet-high` tests, `sonnet-high` reviews |
| 4. Final review and check | 3 | `opus-medium`, `haiku-xhigh` |

---

### Task 1: Schema, services and API

**Files:** the `be/` rows and generated files above. Test: `be/tests/integration/test_categories.py`, `test_tags.py`, `test_keyword_labels.py` (create); `test_keywords.py`, `test_schema.py`, `test_app.py` (modify).

Over ten files, but one agent writes them: they share one contract, and most are Opus-only areas.

**Interfaces (produces):**

- `values.py`: `parse_id(value: str) -> uuid.UUID | None`, `is_storable(text: str) -> bool`
- `names.py`: `MAX_NAME_LENGTH = 50`, `class InvalidName(ValueError)`, `class DuplicateName(Exception)`, `checked_name(name: str) -> str`, `normalized_name(name: str) -> str`
- `categories.py`:
  - `Category(id, name, keyword_count: int)`, `CategoryList(items: list[Category], uncategorized_count: int)`
  - `CategoryKeyword(id, text, created_at)`, `CategoryDetail(id, name, keywords: list[CategoryKeyword])`
  - `list_categories(db, user_id) -> CategoryList`
  - `create_category(db, user_id, name: str) -> Category`
  - `get_category(db, user_id, category_id: str) -> CategoryDetail | None`
  - `rename_category(db, user_id, category_id: str, name: str) -> Category | None`
  - `delete_category(db, user_id, category_id: str) -> bool`
- `tags.py`: `Tag(id, name, keyword_count: int)`; `list_tags -> list[Tag]`, `create_tag`, `rename_tag`, `delete_tag`, with the same shapes
- `keyword_labels.py`: `set_category(db, user_id, keyword_id: str, category_id: str | None) -> bool`, `add_tag(db, user_id, keyword_id: str, tag_id: str) -> bool`, `remove_tag(...) -> bool`. False means not found
- `keywords.py`: `Label(id: uuid.UUID, name: str)`; `KeywordDetail`, which is `Keyword` plus `category: Label | None` and `tags: list[Label]`; `get_keyword(...) -> KeywordDetail | None`
- The endpoints and answers in spec section 7

**Decisions:**

- **Schema.** `category` and `tag`: check `name_not_blank` (`name ~ '\S'`), unique (`user_id`, `normalized_name`) and (`user_id`, `id`), `user_id` to `user` with cascade. `keyword_tag`: primary key (`keyword_id`, `tag_id`), index (`user_id`, `tag_id`), check `origin_known`, `user_id` to `user` and both composite foreign keys with cascade. `keyword`: index (`user_id`, `category_id`), check `category_origin_known`, and check `category_has_origin` (`category_id is null or category_origin is not null`).
- The category foreign key on `keyword` uses `ondelete="SET NULL (category_id)"`. The installed SQLAlchemy both writes and reads that form. Without the column list Postgres would also empty `user_id`.
- `normalized_name`: NFC, then `" ".join(name.split())`, then `lower()`, then NFC again, because lowercasing can split a letter.
- `checked_name` returns the trimmed name and refuses, in this order: empty, over 50 code points, not storable.
- **Duplicates.** Create and rename catch `UniqueViolation` the way `create_account` does, roll back, and raise `DuplicateName`. No check before the write, so simultaneous requests are safe.
- **Locks.** `delete_category` locks the category row (`for update`), clears `category_id` and `category_origin` on its keywords, deletes the row, then commits once. `set_category` and `add_tag` first select the category or tag with `for key share`, so they wait for a running deletion and then find nothing. All of them lock the category or tag before any keyword, which rules out a deadlock.
- `set_category` writes origin `user`, also when `category_id` is `None`. `add_tag` uses `on conflict do nothing`. `remove_tag` succeeds when both items belong to the user, whether or not they were linked.
- Lists are ordered by `normalized_name`. The frontend sorts again by Vietnamese rules. A category's keywords are newest first, like the library.
- **API.** Requests: `NameRequest(name: str)` and `SetCategoryRequest(category_id: str | None)`, where the field is required. A malformed ID in the body is `NOT_FOUND`; a wrong type is `INVALID_INPUT`. `InvalidName` becomes `ApiError(422, "INVALID_INPUT", "name")` and `DuplicateName` becomes `ApiError(409, "DUPLICATE", "name")`.
- `GET /api/keywords/{id}` answers with `KeywordDetailResponse`, a subclass of `KeywordResponse`. The list and `POST` keep `KeywordResponse`.

- [x] **Step 1:** Write the code and run `make api-types`. In `be/`: `uv run ruff check && uv run ruff format --check && uv run mypy`. In `fe/`: `npm run typecheck`. Expected: all pass, and the generated files show only the endpoints and fields of spec section 7.
- [x] **Step 2:** Confirm that the quick add thread has finished its final check. Do not run a database test before that.
- [x] **Step 3:** In `test_keywords.py`, update the three places that pin the single answer (near lines 109, 204 and 281) to include `category` equal to `None` and `tags` equal to `[]`. Change nothing else there.
- [x] **Step 4:** Add these tests, through the API unless noted. Rows marked *both* exist for categories and for tags.

| Test | Asserts |
| --- | --- |
| `test_creating` *both* | `"  Philosophy "` gives 201 with exactly `id`, `name == "Philosophy"`, `keyword_count == 0`, and it is in the list |
| `test_the_same_name_is_refused` *both* | With "Philosophy" stored, `"philosophy"`, `" PHILOSOPHY "`: 409 `DUPLICATE`, field `name`. "Học  máy" against "học máy", and composed against decomposed "Triết học": the same. One row remains. Renaming another item to it: 409, name unchanged |
| `test_names_that_may_coexist` | "bán" and "bàn"; a category and a tag called "Philosophy"; the same name in accounts A and B |
| `test_renaming` *both* | 200 with the new name and the real count. "philosophy" to "Philosophy" on the same item: 200 |
| `test_name_limits` *both* | 50 × `"a"` and 50 × `"😀"`: 201. `""`, `"   "`, 51 × `"a"`, `"a\u0000b"`, `"a\ud800b"`, `null`, a number, a missing name: 422 `INVALID_INPUT`, field `name`, nothing stored |
| `test_a_keyword_appears_in_its_category` | After `PUT` with the ID: the category's keywords, its count, `uncategorized_count` and the keyword's `category` all agree. Moving it to another category removes it from the first |
| `test_deleting_a_category_keeps_its_keywords` | 5 keywords, one with a tag: 204, all 5 still listed with the same text and time, the tag kept, `uncategorized_count` up by 5, `category_origin` empty in the table |
| `test_deleting_a_tag_keeps_its_keywords` | 204, keywords unchanged, the tag gone from their answers |
| `test_origin_of_a_choice` | `user` after choosing a category, after choosing `null`, and on an added tag |
| `test_repeating_a_tag_request` | Adding twice and removing twice: 204 each time, one link, then none |
| `test_another_accounts_items_answer_like_missing_ones` | For every endpoint with an ID in its path or body: B's ID, a random ID and `"abc"` give the same status, body and headers apart from the date. A's keyword with B's category, and with B's tag, are included. Nothing in either account changes. The same call with A's own ID succeeds |
| `test_lists_hold_only_the_users_own_items` *both* | A's names and counts are not affected by B's rows |
| `test_every_endpoint_needs_a_session` | 401 `UNAUTHENTICATED` for all 12 |
| `test_changes_need_our_origin` | Signed in, `Origin: https://evil.test`: 403 `FORBIDDEN_ORIGIN` for all 9 changing endpoints, nothing changed |
| `test_two_creations_at_once` *both*, service | Two sessions in two threads: one succeeds, one raises `DuplicateName` |
| `test_assigning_while_the_category_is_deleted`, service | One session holds the uncommitted deletion while `set_category` runs in a thread. After the commit it returns false, and the keyword has no category |
| `test_every_function_ends_its_transaction`, service | `db.in_transaction()` is false after success, not found and refusal, for each function |

- [x] **Step 5:** In `test_schema.py`: a keyword of A with B's category, and a `keyword_tag` row joining A's keyword to B's tag, each raise `ForeignKeyViolation`; a category without an origin raises `CheckViolation`; a keyword from before `0003` ends with no category and no origin, written like `test_existing_keywords_become_new`; deleting a user deletes their categories, tags and links and nobody else's. In `test_app.py`: add `GET /api/categories` and `GET /api/tags`, signed in, 200, to the rows of `test_an_answer_is_never_stored`.
- [x] **Step 6:** Run `uv run pytest tests/integration`. Expected: all pass, including the existing test that the migrations match the models.
- [x] **Step 7:** Review the diff, fix serious findings, then commit: `feat: add categories and tags to the API`.

---

### Task 2: UI prototype

**Files:** Create `docs/design/categories-and-tags/code.html`

One file that opens in a browser, with working sample data and a switcher for the states. It copies its tokens from the `@theme` block of `fe/src/app/globals.css` and has no other colour literals.

- [x] **Step 1:** Build the three screens of spec section 5: the management page, one category, and a keyword with its two new sections. States: empty lists, 50-character names, every error, saving, both kinds of deletion with and without keywords, each at desktop width and 375 px.
- [x] **Step 2:** The root checks it against spec section 5 and the token rule.
- [x] **Step 3:** The project owner opens it and accepts it. **No UI code before this.**
- [x] **Step 4:** Commit with the spec and this plan: `docs: add the categories and tags spec, plan and prototype`.

---

### Task 3: Frontend

**Files:** the `fe/src/` rows above. Test: `fe/tests/unit/label-requests.test.ts`, `fe/tests/e2e/categories.spec.ts` (create); `fe/tests/unit/session-and-keywords.test.ts`, `fe/tests/e2e/fixtures.ts` (modify).

**Interfaces:**

- Consumes: the generated types from Task 1; `api` from `@/lib/api/browser`; `createServerApi` and `unexpectedAnswer` from `@/lib/api/server`; `signInPath` from `@/lib/return-path`.
- Produces:
  - `labels.ts`: `type Label = { id: string; name: string }`, `type CountedLabel = Label & { keywordCount: number }`, `listCategories(): Promise<{ items: CountedLabel[]; uncategorizedCount: number }>`, `getCategory(id): Promise<{ id; name; keywords: { id; text; createdAt: Date }[] } | null>`, `listTags(): Promise<CountedLabel[]>`. Items are sorted with `Intl.Collator("vi")`
  - `label-requests.ts`:
    - `type LabelKind = "category" | "tag"`
    - `type LabelProblem = "empty" | "too-long" | "duplicate" | "refused" | "gone" | "signed-out" | "not-saved"`
    - `findNameProblem(kind, name): "empty" | "too-long" | "duplicate" | null`
    - `createLabel(kind, name)`, `renameLabel(kind, id, name)`, `deleteLabel(kind, id)`, `setCategory(keywordId, categoryId: string | null)`, `addTag(keywordId, tagId)`, `removeTag(keywordId, tagId)`. Each returns `Promise<LabelProblem | null>`, where `null` means saved, and never throws
    - `labelMessage(kind, problem): string`, with the copy of the spec's error table

**Decisions:**

- `findNameProblem` counts code points after trimming. It answers `duplicate` only for a category that normalizes to "chưa phân loại" (spec rule 6). Every other duplicate comes from the server.
- Each request carries `AbortSignal.timeout(10_000)`. Only the documented success status counts: 201, 200 or 204. 401 is `signed-out`, 404 is `gone`, 409 is `duplicate`, 422 is `refused`, and everything else is `not-saved`. An answer of 200 to a create or delete is therefore not a success.
- `LabelList` is one client component for both columns, with `kind` as a prop. It receives its items from the server page and keeps none of its own; after a change it calls `router.refresh()`. The button that started a request stays disabled until the refresh has finished, through `useTransition`, so an old row cannot be pressed again.
- A ref blocks a second submit before React renders again. Buttons are disabled until JavaScript runs, with the pattern in `sign-in-form.tsx`. Saving happens in a form's `submit` event, so Enter that finishes a Vietnamese input method's composition does not save.
- Only one deletion can be waiting for confirmation, across both lists. Several names can be edited at once, so no typed text is lost. The page therefore holds which row is being confirmed, and each row holds its own rename.
- Focus follows spec section 5. Opening a confirmation focuses "Hủy"; Esc or "Hủy" returns the focus to "Xóa". After a category is saved or cancelled it goes to "Đổi", after a tag is added to the tag list (or the "Tag" heading when none is left to add), after a tag is removed to the "Tag" heading, and after a failed save to the field or button it came from. Headings that receive focus have `tabIndex={-1}`.
- A rename field has the accessible name "Đổi tên {name}". Button text does not change while saving.
- `globals.css` gains `--color-danger-soft: #fdecea`, the background of error boxes.
- `KeywordLabels` is one client component for both sections of the keyword page. It shows a tag list only when some tag is not yet on the keyword.
- `NotFoundMessage` gains optional `href` and `label`, which default to the library link. The category page passes `/categories` and "Về category và tag".
- No `loading.tsx` under `categories/[id]`: it would send status 200 before `notFound()` runs.
- The category page shows keyword text exactly as the library does, including shortened links, through a shared `KeywordLink` moved out of the library page. Dates use `formatDate`, not the format in the prototype.
- Two writers in turn, to keep each small: first the shared files, the management page and the category page; then the keyword page. One test writer and one review cover both.

- [x] **Step 1:** With the quick add branch finished, merge `main`, which contains it, into this branch. Done before Task 1.
- [x] **Step 2:** Write the code against the accepted prototype. Run `npm run typecheck && npm run lint` in `fe/`. Expected: both pass.
- [x] **Step 3:** Unit tests in `label-requests.test.ts`, against a local HTTP server as in `session-and-keywords.test.ts`: the name limits with 50 and 51 × `"😀"`; " chưa  phân LOẠI " is a duplicate for a category and fine for a tag; each status above maps to its problem, for each function; 200 with HTML and a closed connection give `not-saved`; an empty name sends no request; every pair of kind and problem has the spec's message. In `session-and-keywords.test.ts`: the single keyword gains `category` and `tags`.
- [x] **Step 4:** Add a worker-scoped `accountOrganizer` with 6 keywords to `fixtures.ts`, so that no other test's lists change. Browser tests in `categories.spec.ts`, each with names of its own:

| Test | Asserts |
| --- | --- |
| AC1 | Create "Philosophy", assign it on a keyword's page, follow its link: the keyword is there, and the count is 1 |
| AC2 | Creating "philosophy" shows the exact message, the text stays, focus is in the field |
| AC3 | A category with 5 keywords: the confirmation says 5. After it, "Chưa phân loại" is up by 5 and the library still has all of them |
| Tags | Create, add to a keyword, remove, rename, delete. The delete confirmation has the exact copy |
| Reserved name | "chưa phân loại" as a category shows the duplicate message, and no request is sent |
| Enter twice | One request, one row, no error |
| Cancelling | Esc while renaming and "Hủy" on a deletion change nothing, and focus returns to the button |
| Changing a category | Arrow keys in the list send nothing until "Lưu" |
| Stale page | Delete in a second tab, then rename in the first: the exact "không còn nữa" message |
| Deleted category's page | Browser Back to it: status text "Không tìm thấy category này." and the link back |
| Failed save | The request is aborted: exact message, text kept, the next try succeeds |
| Expired session | Cookies cleared: message and link; after signing in in the new tab, saving works |
| Another account | B's category page answers 404 with the same page as a random ID and "abc" |
| Keyboard alone | Create, rename, delete and assign, with the focus checked after each |
| Phone, 375 px | All three screens with 50-character names without spaces: `scrollWidth` equals `clientWidth` |

- [x] **Step 5:** Run `npm test`, then `npm run test:e2e -- tests/e2e/categories.spec.ts tests/e2e/workspace.spec.ts`. Expected: all pass. If the Back test shows an old copy, stop and report it to the root.
- [x] **Step 6:** Review the diff against the brief and the prototype, fix serious findings, then commit: `feat: manage categories and tags`.

---

### Task 4: Final review and check

- [x] **Step 1:** `opus-medium` reviews the whole branch against the spec, this plan and `REVIEW.md`. Fix every Critical and Important finding, in two rounds at most.
- [x] **Step 2:** `haiku-xhigh` runs `make check` once on the final code. Expected: exit status 0.
- [x] **Step 3:** Tick the finished steps, set the status lines of the spec and this plan, record `done` in the tracker with the result of `make check`, and commit: `docs: record the categories and tags results`.
- [x] **Step 4:** Report to the project owner and ask how to integrate the branch. It goes in after quick add keyword. An existing development database then needs `make db` once.
