# Quickly add a keyword (US-CAP-02)

**Tracking ID:** quick-add-keyword

Date: 2026-12-26. Status: implemented on 2026-12-27; approved by the project owner on 2026-12-26. On 2026-12-27 they added links: one field takes a keyword or a link. They approved that change (marked **Links** in sections 2, 4, 5, 7, 9 and 12) the same day.
Story: [US-CAP-02 in Notion](https://app.notion.com/p/44147eb4cb2181a39e38cd50bf329d8c). Requirements: FR-CAP-02, NFR-01, NFR-06.
Shared architecture: [2026-12-26-architecture.md](2026-12-26-architecture.md).

## 1. Purpose

A learner who meets a new idea can write it down at once, from whichever page they are on, and carry on with what they were doing.

It has failed if typed text is lost when saving fails, or if adding a keyword takes the learner away from the page they were reading.

## 2. Scope

**Included**

- An "Thêm keyword" (add keyword) button and dialog on every page that shows the sidebar. Today these are the library and the keyword detail page.
- `POST /api/keywords`.
- **Links:** the same field also takes a web address. It is saved like a keyword, and its page can open the address.
- A study status on every keyword, shown in the library. It is always `New` in this story.

**Not included**

| Left out | Where it belongs |
| --- | --- |
| Adding several keywords at once | US-CAP-03 |
| Detecting duplicates. Adding the same text twice creates two keywords | US-CAP-04 |
| Editing and deleting | US-CAP-05 |
| Changing the status, or showing it on the detail page | US-ORG-05 |
| Starting AI enrichment | US-ENR-01 |
| The remaining AI runs shown in the mock | US-ENR-05 |
| A keyboard shortcut that opens the dialog | No story |
| Reading the web page behind a link, or fetching its title | US-ENR-01, which must first decide how a link is researched |
| A link attached to a keyword as a second field | No story. The project owner chose the single field |

## 3. Approaches considered

**Where the learner types**

| Approach | Trade-off |
| --- | --- |
| **Dialog opened from the sidebar (chosen)** | Works on every page, keeps the page behind it, and matches the mock |
| A field that is always visible in the sidebar | One step fewer, but cramped, with little room for errors and for the later duplicate warning |
| A separate page | Simplest to build, but the learner loses their place |

**After saving**

| Approach | Trade-off |
| --- | --- |
| **Close the dialog and stay on the page (chosen by the project owner)** | Does not interrupt. Outside the library, the learner sees only a confirmation with a link |
| Go to the library | The new keyword is visible at once, but the learner loses their place |
| Keep the dialog open | Fast for several keywords, but it must be closed by hand and overlaps US-CAP-03 |

## 4. What the user sees

The UI is in Vietnamese. Text in quotes is the exact copy. The mock is the visual reference, without the parts listed in section 2.

### Dialog

```
Thêm keyword                        Đóng
Keyword hoặc liên kết
[ spaced repetition                    ]
                                [ Thêm ]
```

- The "Thêm keyword" button is in the sidebar, above the menu.
- When the dialog opens, the field is empty and has the focus. Focus stays inside the dialog while it is open.
- Enter or "Thêm" saves. While saving, the button is disabled and reads "Đang thêm…", and a second Enter does nothing.
- Esc or "Đóng" closes the dialog and discards the text. Clicking outside does not close it, so a stray click loses nothing. The dialog cannot be closed while it is saving.
- After closing, the focus returns to the "Thêm keyword" button.

### After saving

- The dialog closes and the learner stays on the page.
- A confirmation reads "Đã thêm “spaced repetition”.", with a "Đóng" button. Outside the library it also has the link "Xem trong thư viện". Long text is shortened with an ellipsis, for a link too.
- The confirmation stays until the learner closes it, adds another keyword or leaves the page. It covers neither the sidebar button nor the dialog.
- In the library, the new keyword appears at the top without a manual reload.

### Library

Each row shows the keyword, its status and the date added. The status label is `New`, in English as in the mock and the requirements.

**Links:** a long keyword wraps, but a link stays on one line and is shortened with an ellipsis. Its `title` holds the whole address. The row leads to the item's own page, like every other row.

### A link's own page (**Links**)

The page shows the address, at most three lines of it, the date added, and "Mở liên kết", which opens the address in a new tab. A keyword's page does not change.

### Errors

Errors appear inside the dialog, next to the field. The typed text always stays, and the focus returns to the field. Screen readers announce both errors and the confirmation.

| Situation | Message |
| --- | --- |
| Empty, or only whitespace | "Nhập keyword hoặc liên kết." |
| Keyword longer than 300 characters | "Keyword dài tối đa 300 ký tự." The text is not cut |
| Link longer than 2,048 characters | "Liên kết dài tối đa 2.048 ký tự." The text is not cut |
| The session expired | "Phiên đăng nhập đã hết hạn. Đăng nhập lại rồi thử lại." with the link "Đăng nhập lại", which opens the sign-in page in a new tab. The learner can then save from the original tab |
| The server refuses the text for another reason | "Nội dung này có ký tự không dùng được. Sửa lại rồi thử lại." |
| Network or server error, or no answer within 10 seconds | "Chưa lưu được. Kiểm tra kết nối rồi thử lại." |

## 5. Rules

1. **Whitespace** at both ends is removed before saving. Everything else is stored as typed, including capitals and inner spaces.
2. **Length** is 1 to 300 characters for a keyword and 1 to 2,048 for a link, after trimming, counted as Unicode code points in both parts. The browser checks first; the server always checks again.
3. **Text the database cannot store**, such as a NUL character or invalid Unicode, is refused as `INVALID_INPUT` and never causes a server error.
4. **The owner** comes from the session. A `user_id` in the request is ignored.
5. **A new keyword** always gets the status `new` and the server's current time.
6. **Links:** trimmed text is a link when it starts with `http://` or `https://`, in any letter case, has something after that, and contains no whitespace. Everything else is a keyword, so an address followed by a note is a keyword. Only a link gets "Mở liên kết", so an address such as `javascript:` can never be opened.
7. **Links** are stored as typed in `text`. Whether text is a link is worked out from the text and is not stored, so the API and the database do not change.

## 6. API

This changes the contract, so approving this spec approves the change.

| Endpoint | Success | Errors |
| --- | --- | --- |
| `POST /api/keywords` with `text` | 201 with the keyword | 401 `UNAUTHENTICATED`, 403 `FORBIDDEN_ORIGIN`, 413 `BODY_TOO_LARGE`, 422 `INVALID_INPUT` with field `text` |

Every keyword in an answer gains `study_status`, one of `new`, `learning` or `mastered`. This also applies to `GET /api/keywords` and `GET /api/keywords/{id}`.

## 7. Data

One migration adds one column to `keyword`:

| Column | Type | Notes |
| --- | --- | --- |
| `study_status` | text | Required, defaults to `new`. A check constraint allows only `new`, `learning` and `mastered`. Existing keywords become `new` |

It is named `study_status` to keep it apart from AI progress. The length limit is not a database constraint, so changing it later needs no migration.

A link can be longer than the 2,704 bytes that a Postgres B-tree index accepts. US-CAP-04 therefore cannot put a plain unique index on `normalized_text`; a unique index on its hash works.

**Columns that later stories add.** This settles who owns what, because all six wave 3 stories extend this table:

| Column | Story |
| --- | --- |
| `normalized_text`, unique per user among keywords that are not deleted | US-CAP-04. It must first handle duplicates that already exist |
| `deleted_at` | US-CAP-05 |
| Category reference and its origin | US-ORG-02 |
| `folder_id` | US-ORG-03 |
| `search_text` | US-ORG-04 |
| `current_summary_id` | US-ENR-02 |

US-CAP-04 and US-CAP-05 both affect the uniqueness rule. Whichever comes second updates it.

## 8. Code boundaries

| Part | Job |
| --- | --- |
| `create_keyword(db, user_id, text)` in `be/app/services/` | Applies the rules in section 5, saves, ends the transaction and returns the keyword. US-ENR-01 later adds the AI job to the same transaction |
| `POST /api/keywords` in `be/app/api/` | Declares `CurrentUser`, calls the service, turns refused text into `INVALID_INPUT` |
| Add keyword component in `fe/src/components/` | The button, dialog and confirmation. Part of the shared workspace shell, so new pages get it without extra work |

No new dependency is needed. The dialog uses the browser's own `<dialog>` element.

## 9. Testing

| Criterion | Check |
| --- | --- |
| AC1 | E2E: add "spaced repetition" in the library with Enter. It is first, with `New` and today's date, without a manual reload |
| AC1, any page | E2E: add from a keyword's detail page, stay there, then follow the confirmation link to the library |
| AC2 | E2E: only spaces shows "Nhập keyword hoặc liên kết." and creates nothing. Integration: the API refuses it too |
| AC3 | E2E: the request fails, the error appears, the text is still there, and a retry succeeds |
| Expired session | E2E: the message and the text stay, and saving works after signing in again in another tab |
| Data isolation | Integration: B never sees a keyword that A added, and a `user_id` in the request is ignored |
| Access | Integration: 401 without a session, 403 with a foreign `Origin`. Nothing is created |
| Text rules | Integration: trimming, 300 and 301 characters, Vietnamese diacritics, emoji, NUL, invalid Unicode |
| **Links** | Integration: 2,048 and 2,049 characters, and the 300 limit for an address followed by a note. E2E: add a link, see it first in the library on one line, open its page, and check where "Mở liên kết" leads. A `javascript:` address gets no such button |
| Existing data | Integration: keywords from before the migration get `new` |
| Double submit | E2E: pressing Enter twice quickly creates one keyword |
| NFR-01 | Measured once before completion: 20 adds in the library with a production build and an emulated 4G connection. At least 19 show the keyword within 1 second of Enter. Measure again after deployment |
| NFR-06 | E2E: open, type, save, and close with Esc, all without a mouse. The focus returns to the button |
| Narrow screen | E2E: the dialog fits a phone screen without horizontal scrolling |

## 10. Known limits

- If the connection drops after the server has saved but before the answer arrives, trying again creates a second keyword. US-CAP-04 will catch this.
- Other open tabs show the new keyword only after a reload.

## 11. Order of work

1. `refactor/fe-be-split` is merged into `main`, and this work gets its own branch from there.
2. The project owner accepts a UI prototype in `docs/design/quick-add-keyword/code.html` before any UI code.

## 12. Decided by the spec author

- The 300-character limit and the 10-second timeout.
- **Links:** the 2,048-character limit, and the new wording of three messages so that they fit both a keyword and a link. "Thêm keyword" stays as the name of the button and the dialog.
- Clicking outside does not close the dialog.
- Signing in again happens in a new tab, so the typed text survives.
- The confirmation does not disappear by itself.
