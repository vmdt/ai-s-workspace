# Manage categories and tags (US-ORG-02)

**Tracking ID:** categories-and-tags

Date: 2026-12-27. Status: approved by the project owner and built on 2026-12-27.
Story: [US-ORG-02 in Notion](https://app.notion.com/p/44147eb4cb218172bfb8f96b48e856af). Requirements: FR-ORG-02, BR-04, NFR-05. Confirmed assumptions: AS-04, AS-07.
Shared architecture: [2026-12-26-architecture.md](2026-12-26-architecture.md).

## 1. Purpose

A learner groups keywords in a way that fits how they study: one main category per keyword, and any number of tags.

It has failed if deleting a category or tag ever deletes a keyword, or if one account can see, use or guess another account's categories or tags.

## 2. Scope

**Included**

- A "Category và tag" page, linked from the sidebar: create, rename and delete categories and tags.
- A page for each category that lists its keywords.
- On a keyword's page: choose its category, add and remove tags.

**Not included**

| Left out | Where it belongs |
| --- | --- |
| AI choosing categories and tags, and the "Phân loại" page | US-ORG-01 |
| Filtering the library, and a category column in it | US-ORG-04 |
| Folders | US-ORG-03 |
| Choosing a category while adding a keyword | No story |
| Creating a category or tag from a keyword's page | No story. The page links to "Category và tag" instead |
| Category colors, which the mock shows in other screens | No story. All labels look the same for now |
| Undo after deleting a category or tag | No story. A confirmation comes first |

## 3. Why this story now

Six wave 3 stories follow US-CAP-02, which is being built. This one was chosen because most of it is new files, it is the highest priority after US-ENR-01, and it unblocks US-ORG-04 and US-ORG-01.

| Story | Why not now |
| --- | --- |
| US-ENR-01 (P0) | Extends `create_keyword`, the function US-CAP-02 is writing, and first needs a choice of paid AI and search providers |
| US-CAP-04 (P1) | Changes the add dialog and `create_keyword` |
| US-ORG-05 (P1) | Builds on the `study_status` column and labels from US-CAP-02 |
| US-CAP-05 (P2), US-ORG-03 (P3) | Lower priority. US-CAP-05 also changes every keyword query |

Section 11 says which steps can run beside US-CAP-02 and which must wait.

## 4. Approaches considered

**Where a learner sees the keywords of a category (AC1)**

| Approach | Trade-off |
| --- | --- |
| **A page for each category (chosen)** | Meets AC1 without touching the library, which US-CAP-02 is changing. US-ORG-04 may later replace it with a library filter |
| A category filter in the library | One place for everything, but it is US-ORG-04 and collides with US-CAP-02 |
| Only a count and a label on the keyword | Least work, but the learner cannot see what is in a category |

**How tags are saved on a keyword**

| Approach | Trade-off |
| --- | --- |
| **One request per tag added or removed (chosen)** | Two open tabs cannot undo each other's changes |
| Sending the whole list each time | One endpoint, but the last tab to save silently wins |

**One table or two for categories and tags**

| Approach | Trade-off |
| --- | --- |
| **Two tables (chosen)** | Matches the architecture. Each foreign key can point only at the right kind |
| One table with a type column | Less repetition, but the database could no longer stop a tag from being used as a category |

## 5. What the user sees

The UI is in Vietnamese. Text in quotes is the exact copy. The visual references are the screens "US-ORG-02" and "Chi tiết keyword" of the [mock UI](https://claude.ai/artifact/VjoxuNQ9k1BFpYeAe1tpCz), without the parts listed in section 2.

### Sidebar

A new item "Category và tag" under "Thư viện". It is marked as current on the management page and on each category's page.

### "Category và tag" page (`/categories`)

```
Category và tag

Category                                      Tag
Tên category mới                              Tag mới
[                    ] [Tạo category]         [            ] [Tạo tag]

Philosophy     5 keyword   Đổi tên  Xóa       trí nhớ   2 keyword   Đổi tên  Xóa
Technology     2 keyword   Đổi tên  Xóa       học tập   1 keyword   Đổi tên  Xóa
Chưa phân loại 3 keyword                      Mỗi keyword có một category chính
                                              và nhiều tag.
```

- Both lists are in Vietnamese alphabetical order. "Chưa phân loại" (Uncategorized) is always last and cannot be renamed or deleted.
- A category's name links to its page.
- Tags are rows with the same actions as categories, not the plain labels in the mock, because FR-ORG-02 also asks for renaming and deleting tags.
- With none yet, the lists say "Chưa có category nào." and "Chưa có tag nào.". "Chưa phân loại" still shows.
- **Create:** Enter or the button saves. The new item appears in its place in the list, the field is emptied and keeps the focus.
- **Rename:** "Đổi tên" turns the name into a field holding the current name, with "Lưu" and "Hủy". Enter saves and Esc cancels. The focus then returns to "Đổi tên".
- **Delete:** "Xóa" opens a confirmation inside the row, with "Hủy" and a red button. Only one confirmation is open at a time.

| Deleting | Confirmation | Button |
| --- | --- | --- |
| A category with keywords | "5 keyword sẽ chuyển sang Chưa phân loại, không bị xóa." | "Xóa category" |
| An empty category | "Category này chưa có keyword nào." | "Xóa category" |
| A tag in use | "Tag sẽ được gỡ khỏi 2 keyword. Keyword không bị xóa." | "Xóa tag" |
| An unused tag | "Tag này chưa gắn với keyword nào." | "Xóa tag" |

After deleting, the row disappears, the "Chưa phân loại" count goes up, and the focus moves to the heading of that list.

### Category page (`/categories/{id}`)

A link "Về category và tag", the category's name as the heading, and its keywords, newest first, each with its date and a link to its page. When empty: "Chưa có keyword nào trong category này." A category that does not exist shows "Không tìm thấy category này." with a link back.

### Keyword page

Two new sections under the date added:

- **"Category"** shows the category's name as a link to its page, or "Chưa phân loại". "Đổi" replaces it with a list of all categories plus "Chưa phân loại", and the buttons "Lưu" and "Hủy". Nothing is saved until "Lưu", so moving through the list with the arrow keys changes nothing.
- **"Tag"** shows each tag with a remove button, whose accessible name is "Gỡ tag trí nhớ". Below it, a list "Thêm tag" holds the tags this keyword does not have, with the button "Thêm". With no tags on the keyword it says "Chưa có tag nào.".
- A link "Quản lý category và tag" leads to the management page.

### While saving, and errors

While a request runs, the button that started it is disabled and a second press does nothing. An error appears next to the field or row it concerns, and typed text stays. Screen readers announce errors.

| Situation | Message |
| --- | --- |
| Empty name | "Nhập tên category." or "Nhập tên tag." |
| Longer than 50 characters | "Tên dài tối đa 50 ký tự." The text is not cut |
| Name already used | "Đã có category này. Tên không phân biệt chữ hoa và chữ thường." or the same with "tag" |
| The server refuses the name for another reason | "Tên này có ký tự không dùng được. Sửa lại rồi thử lại." |
| The item was deleted meanwhile, for example in another tab | "Mục này không còn nữa. Tải lại trang để xem danh sách mới." |
| The session expired | "Phiên đăng nhập đã hết hạn. Đăng nhập lại rồi thử lại." with the link "Đăng nhập lại", which opens in a new tab |
| Network or server error, or no answer within 10 seconds | "Chưa lưu được thay đổi. Kiểm tra kết nối rồi thử lại." |

## 6. Rules

1. **BR-04:** deleting a category or tag never deletes a keyword.
2. **One category, many tags (AS-04):** a keyword has at most one category and each tag at most once.
3. **Names** are trimmed at both ends and otherwise stored as typed. They have 1 to 50 characters after trimming, counted as Unicode code points. Text the database cannot store is refused as `INVALID_INPUT`. The browser checks first; the server always checks again.
4. **Same name:** two names are the same after Unicode NFC, trimming, collapsing repeated whitespace and lowercasing. Diacritics count, so "bán" and "bàn" differ. Names are unique per account among categories, and separately among tags. A category and a tag may share a name, and so may two accounts.
5. **Renaming** may change only the capitals of a name, such as "philosophy" to "Philosophy". That is not a duplicate of itself.
6. **"Chưa phân loại"** is the absence of a category, not a stored row. The browser refuses it as a category name, with the duplicate message. The server does not, because UI text exists only in `fe/`.
7. **Origin (BR-02):** every category and tag assignment records who made it. This story only ever writes `user`. Choosing "Chưa phân loại" by hand also counts as the learner's choice. Losing a category because it was deleted does not, so US-ORG-01 may later suggest a new one.
8. **Repeating a request** is harmless: adding a tag the keyword already has, or removing one it does not have, succeeds and changes nothing.
9. **Ownership:** the owner comes from the session. Someone else's keyword, category or tag gives the same `NOT_FOUND` as one that does not exist or a malformed ID.

## 7. API

This changes the contract, so approving this spec approves the change.

| Endpoint | Success |
| --- | --- |
| `GET /api/categories` | 200 with `items` (`id`, `name`, `keyword_count`) and `uncategorized_count` |
| `POST /api/categories` with `name` | 201 with the category |
| `GET /api/categories/{id}` | 200 with `id`, `name` and `keywords` (`id`, `text`, `created_at`) |
| `PATCH /api/categories/{id}` with `name` | 200 with the category |
| `DELETE /api/categories/{id}` | 204 |
| `GET /api/tags` | 200 with `items` (`id`, `name`, `keyword_count`) |
| `POST /api/tags` with `name` | 201 with the tag |
| `PATCH /api/tags/{id}` with `name` | 200 with the tag |
| `DELETE /api/tags/{id}` | 204 |
| `PUT /api/keywords/{id}/category` with `category_id`, an ID or `null` | 204 |
| `PUT /api/keywords/{id}/tags/{tag_id}` | 204 |
| `DELETE /api/keywords/{id}/tags/{tag_id}` | 204 |

`GET /api/keywords/{id}` gains `category` (`id` and `name`, or `null`) and `tags` (a list of `id` and `name`). The keyword list and `POST /api/keywords` do not change.

| Error | When |
| --- | --- |
| 401 `UNAUTHENTICATED` | Every endpoint, without a session |
| 403 `FORBIDDEN_ORIGIN`, 413 `BODY_TOO_LARGE` | Existing checks, on every request that changes something |
| 404 `NOT_FOUND` | Rule 9 |
| 409 `DUPLICATE` with field `name` | Creating or renaming to a name already used. New in the code |
| 422 `INVALID_INPUT` with the field | Rule 3, or a value of the wrong type |

The architecture says `DUPLICATE` carries the ID of the existing item. Nothing here needs that ID, and the error format cannot hold one today. US-CAP-04 needs it and adds it.

## 8. Data

One migration, after the one from US-CAP-02.

| Table | Columns | Constraints |
| --- | --- | --- |
| `category` | `id`, `user_id`, `name`, `normalized_name`, `created_at` | Unique (`user_id`, `normalized_name`) and (`user_id`, `id`). Name not blank |
| `tag` | The same | The same |
| `keyword_tag` | `user_id`, `keyword_id`, `tag_id`, `origin`, `created_at` | Primary key (`keyword_id`, `tag_id`). Foreign keys (`user_id`, `keyword_id`) and (`user_id`, `tag_id`), both deleted with their parent. `origin` is `ai` or `user` |
| `keyword`, new columns | `category_id`, `category_origin`, both optional | Foreign key (`user_id`, `category_id`). `category_origin` is `ai` or `user`, and required when there is a category |

- `user_id` is required everywhere and refers to `user`, deleted with the account.
- Because the foreign keys include `user_id`, the database itself refuses to connect data from two accounts.
- Deleting a category empties only `category_id`, never `user_id`. Postgres supports this per column. The service also clears `category_origin`, in the same transaction.
- Existing keywords become uncategorized with no origin.
- Two simultaneous requests for the same name are settled by the unique constraint: one succeeds, the other gets `DUPLICATE`.

**For later stories**

- US-ORG-01 must decide how to remember a tag the learner removed, so AI does not add it back.
- US-CAP-05 adds `deleted_at`. Whichever of the two stories comes second makes the counts and the category page skip deleted keywords.

## 9. Code boundaries

| Part | Job |
| --- | --- |
| `be/app/services/categories.py`, `tags.py` (new) | List, create, rename, delete. `categories.py` also reads one category with its keywords |
| A shared name helper in `be/app/services/` (new) | Rules 3 and 4, used by both |
| `be/app/services/keyword_labels.py` (new) | Set the category, add and remove a tag |
| `be/app/services/keywords.py` | `get_keyword` also returns the category and tags |
| `be/app/api/categories.py`, `tags.py` (new), `keywords.py` | Routes. Each declares `CurrentUser` |
| `fe/src/app/categories/` (new) | The two pages. Each calls `requireUser` itself |
| `fe/src/lib/` (new files) | Reading for pages, and the browser's requests with their errors |
| `fe/src/components/workspace-shell.tsx` | One more menu item |
| `fe/src/components/keyword-link.tsx` (new), `fe/src/app/library/page.tsx` | One way to show a keyword in a list, used by the library and the category page |
| `fe/src/app/keywords/[id]/page.tsx` | The two new sections, as a component of their own |

Every service function takes `db`, then `user_id`, and ends its transaction on every path. No new dependency is needed.

## 10. Testing

| Criterion | Check |
| --- | --- |
| AC1 | E2E: create "Philosophy", assign it on a keyword's page, and find the keyword on the category's page and in its count |
| AC2 | E2E: with "Philosophy" present, creating "philosophy" shows the exact message and keeps the text. Integration: the API answers 409, also when renaming |
| AC3 | E2E: delete a category with 5 keywords. The confirmation says 5, "Chưa phân loại" goes up by 5, and all 5 are still in the library. Integration: the keywords keep their text, date and tags |
| Tags | E2E: create, add to a keyword, remove, rename and delete. Integration: deleting a tag keeps its keywords |
| Data isolation | Integration, for each endpoint that takes an ID: B's keyword, category or tag answers exactly like a random ID and a malformed one, and nothing changes. This includes A's keyword with B's category, and A's keyword with B's tag. Lists and counts contain only the user's own data |
| Database guard | Integration: inserting a link between two accounts' rows directly is refused |
| Access | Integration: 401 without a session, and 403 with a foreign `Origin`, on every endpoint that changes something |
| Name rules | Integration: trimming, 50 and 51 characters, inner whitespace, composed and decomposed Vietnamese, "bán" beside "bàn", emoji, NUL, invalid Unicode, a change of capitals only |
| Origin | Integration: `user` after choosing a category, after choosing "Chưa phân loại" and on added tags. Empty after the category is deleted |
| Same time | Integration: two creations of one name give one row and one `DUPLICATE`. Assigning a category while it is being deleted never fails with a server error |
| Transactions | Integration: each service function ends its transaction after success and after refusal |
| Existing data | Integration: keywords from before the migration are uncategorized |
| Stale page | E2E: renaming a category deleted in another tab shows the message for a missing item |
| Keyboard and screen | E2E: create, rename, delete and assign without a mouse. At 375 px nothing scrolls sideways, including with 50-character names |

## 11. Working beside US-CAP-02

Notion lists US-CAP-02 as a dependency. The two overlap in these files:

| Shared file | US-CAP-02 | This story |
| --- | --- | --- |
| `be/app/db/models.py`, migrations | `study_status`, migration `0002` | New tables and columns, migration `0003` |
| `be/app/services/keywords.py`, `be/app/api/keywords.py` | New status and `POST` | Category and tags on one keyword |
| `be/openapi.json`, `fe/src/lib/api/schema.d.ts` | Regenerated | Regenerated. On a conflict, generate again, never merge by hand |
| `fe/src/components/workspace-shell.tsx` | Add button | Menu item |

US-CAP-02 does not touch the keyword page. This story changes the library page only by moving its keyword link into a shared component; nothing visible changes there.

1. **Now, in parallel:** approve this spec, then write the plan and the UI prototype in `docs/design/categories-and-tags/code.html`. These are new files only.
2. **After the backend task of US-CAP-02 is committed:** write the backend in a separate git worktree, on a branch that contains that commit. The new migration then follows `0002` from the beginning, because a committed migration is never edited.
3. **After US-CAP-02 passes its final check:** run this story's tests, and start the UI code once that branch is merged into this one and the project owner has accepted the prototype.
4. **Merging:** US-CAP-02 first, then this story.

Both checkouts use the same test databases. A database this story has moved to migration `0003` cannot be used by a checkout that does not have that migration, which is why the tests wait.

## 12. Decided by the spec author

- The 50-character limit for names.
- A page for each category instead of a library filter.
- Categories and tags are created only on the management page.
- "Lưu" is needed to change a category, while adding or removing a tag takes effect at once.
- After a category is deleted, AI may later categorize its keywords again.
