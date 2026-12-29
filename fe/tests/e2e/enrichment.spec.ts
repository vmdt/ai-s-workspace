import type { Page, Response } from "@playwright/test";
import { expect, makeAccount, signIn, test } from "./fixtures";

// The backend's stand-ins: `[slow]` makes the search take 5 s, `[no-sources]`
// finds nothing, `[html]` puts HTML in a page name and in the definition.
test.describe.configure({ timeout: 60_000 });

/** A run can wait in the queue behind the slow runs of other tests. */
const runs = { timeout: 30_000 };

const definitionText =
  "Đây là định nghĩa mẫu, dùng khi kiểm thử. Nội dung này không đến từ một dịch vụ AI thật.";
const html = "<b>in đậm</b><script>document.title = 'changed'</script>";
const noSources = "Không tìm thấy nguồn phù hợp cho keyword này.";
const leaveLine = "Bạn có thể rời trang. Quá trình vẫn tiếp tục.";
const unfinished = /Tiến độ AI: (Đang chờ|Đang xử lý)/;

/** The tests of a worker share an account, so each one uses its own texts. */
const unique = (label: string) => `${label} ${crypto.randomUUID().slice(0, 8)}`;

const libraryRow = (page: Page, text: string) =>
  page.getByRole("main").getByRole("listitem").filter({ hasText: text });
const progressRow = (page: Page, text: string) =>
  page.getByRole("row").filter({ hasText: text });
const definition = (page: Page) =>
  page.getByRole("region", { name: "Định nghĩa", exact: true });
const sources = (page: Page) =>
  definition(page)
    .getByRole("list", { name: "Nguồn", exact: true })
    .getByRole("link");
const byAi = (page: Page) => definition(page).getByText("AI viết");
// The page's own live region; the one for added keywords is outside `main`.
const announcement = (page: Page) => page.getByRole("main").getByRole("status");
const opener = (page: Page) =>
  page.getByRole("button", { name: "Thêm keyword" });
const field = (page: Page) => page.getByLabel("Keyword hoặc liên kết");

/** Sends a change as the browser would, with the page's own session. */
async function post(page: Page, path: string, body: unknown): Promise<string> {
  const answer = await page.evaluate(
    async ({ path, body }) => {
      const response = await fetch(path, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify(body),
      });
      return { status: response.status, body: await response.json() };
    },
    { path, body },
  );
  expect(answer.status, `POST ${path}`).toBe(201);
  return answer.body.id;
}

const addKeyword = (page: Page, text: string) =>
  post(page, "/api/keywords", { text });

const runState = (page: Page, keywordId: string) =>
  page.evaluate(async (id) => {
    const response = await fetch("/api/enrichment-status");
    const { items } = await response.json();
    return items.find((item: { keyword_id: string }) => item.keyword_id === id)
      ?.state;
  }, keywordId);

const isProgress = (url: string) =>
  new URL(url).pathname === "/api/enrichment-status";

/** The questions about progress that the browser sends from now on. */
function watchQuestions(page: Page): string[] {
  const asked: string[] = [];
  page.on("request", (request) => {
    if (isProgress(request.url())) asked.push(request.url());
  });
  return asked;
}

async function expectNoOverflow(page: Page): Promise<void> {
  const { scrollWidth, clientWidth } = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    clientWidth: document.documentElement.clientWidth,
  }));
  expect(scrollWidth).toBe(clientWidth);
}

test("AC1: the library shows a new keyword's progress by itself", async ({
  page,
  accountResearcher,
}) => {
  await signIn(page, accountResearcher);
  // Lost by a full page load.
  await page.evaluate(() => document.body.setAttribute("data-same", "page"));
  const text = unique("[slow] Tự cập nhật");

  await opener(page).click();
  await field(page).fill(text);
  await field(page).press("Enter");

  const row = libraryRow(page, text);
  await expect(row).toContainText(unfinished);
  await expect(row).toContainText("Tiến độ AI: Xong", runs);
  await expect(row).toContainText("New");
  await expect(page).toHaveURL("/library");
  await expect(page.locator("body")).toHaveAttribute("data-same", "page");
});

test("AC2: a run goes on after its page is closed", async ({
  page,
  context,
  accountResearcher,
}) => {
  await signIn(page, accountResearcher);
  const id = await addKeyword(page, unique("[slow] Đóng trang"));
  // Asked often, so that most of the slow search is still ahead.
  await expect
    .poll(() => runState(page, id), { intervals: [100], ...runs })
    .toBe("processing");
  await page.goto(`/keywords/${id}`);
  await expect(definition(page)).toContainText("Tiến độ AI: Đang xử lý");
  await page.close();

  const reopened = await context.newPage();
  await reopened.goto(`/keywords/${id}`);
  await expect(definition(reopened)).toContainText("Tiến độ AI: Đang xử lý");
  await expect(definition(reopened)).toContainText(
    "Đang tìm nguồn, bước 1 / 2",
  );
  await expect(byAi(reopened)).toHaveCount(0);

  await expect(byAi(reopened)).toBeVisible(runs);
  await expect(
    definition(reopened).getByText(definitionText, { exact: true }),
  ).toBeVisible();
  await expect(sources(reopened)).toHaveCount(2);
});

test("AC3: a failed run shows its reason beside two finished ones", async ({
  page,
}) => {
  await signIn(page, await makeAccount([]));
  const first = unique("Thứ nhất");
  const failed = unique("[no-sources] Không nguồn");
  const last = unique("Thứ ba");
  for (const text of [first, failed, last]) await addKeyword(page, text);

  await page.goto("/enrichment");

  const cells = (text: string) => progressRow(page, text).getByRole("cell");
  for (const text of [first, last]) {
    await expect(cells(text)).toHaveText(
      [text, "Tiến độ AI: Xong", "Có định nghĩa và nguồn."],
      runs,
    );
  }
  await expect(cells(failed)).toHaveText(
    [failed, "Tiến độ AI: Lỗi", noSources],
    runs,
  );
  // The header and the three keywords.
  await expect(page.getByRole("row")).toHaveCount(4);
});

test("Sources: page names and sites, opened in a new tab", async ({
  page,
  accountResearcher,
}) => {
  await signIn(page, accountResearcher);
  const id = await addKeyword(page, unique("Nguồn tham khảo"));
  await page.goto(`/keywords/${id}`);
  await expect(byAi(page)).toBeVisible(runs);

  const links = sources(page);
  await expect(links).toHaveCount(2);
  const expected = [
    ["Trang thứ nhất", "one.example.test"],
    ["Trang thứ hai", "two.example.test"],
  ];
  for (const [index, [title, host]] of expected.entries()) {
    const link = links.nth(index);
    await expect(link.locator("span")).toHaveText([title, host]);
    await expect(link).toHaveAttribute("href", `https://${host}/page`);
    await expect(link).toHaveAttribute("target", "_blank");
    await expect(link).toHaveAttribute("rel", "noopener noreferrer");
  }
});

test("Untrusted text: HTML from the AI and the web stays text", async ({
  page,
  accountResearcher,
}) => {
  await signIn(page, accountResearcher);
  const id = await addKeyword(page, unique("[html] Thẻ"));
  await page.goto(`/keywords/${id}`);
  await expect(byAi(page)).toBeVisible(runs);
  // Loaded anew, so that the server's HTML carries the text too.
  await page.reload();

  await expect(
    definition(page).getByText(`${definitionText} ${html}`, { exact: true }),
  ).toBeVisible();
  await expect(sources(page).first().locator("span").first()).toHaveText(
    `Trang thứ nhất ${html}`,
  );
  await expect(definition(page).locator("b, script")).toHaveCount(0);
  await expect(page).toHaveTitle(/Keyword/);
});

test("Link: a saved link has no AI status and no definition", async ({
  page,
}) => {
  await signIn(page, await makeAccount([]));
  const link = `https://example.com/${crypto.randomUUID()}`;
  const word = unique("Không phải link");
  const id = await addKeyword(page, link);
  await addKeyword(page, word);

  await page.goto("/library");
  // The other keyword shows that runs are made and shown.
  await expect(libraryRow(page, word)).toContainText("Tiến độ AI:");
  await expect(libraryRow(page, link)).toContainText("New");
  await expect(libraryRow(page, link)).not.toContainText("Tiến độ AI");

  await page.goto("/enrichment");
  await expect(progressRow(page, word)).toHaveCount(1);
  await expect(progressRow(page, link)).toHaveCount(0);

  await page.goto(`/keywords/${id}`);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(link);
  await expect(definition(page)).toHaveCount(0);
  await expect(page.getByRole("main")).not.toContainText("Tiến độ AI");
  await expect(announcement(page)).toHaveCount(0);
});

test("Progress page: menu, order, empty state and roles on a phone", async ({
  page,
}) => {
  await signIn(page, await makeAccount([]));
  const menu = page.getByRole("navigation", { name: "Chính" });
  await menu.getByRole("link", { name: "Tiến độ AI" }).click();
  await expect(page).toHaveURL("/enrichment");
  await expect(page).toHaveTitle(/Tiến độ AI/);
  await expect(menu.getByRole("link")).toHaveText([
    "Thư viện",
    "Tiến độ AI",
    "Category và tag",
  ]);
  await expect(menu.locator('[aria-current="page"]')).toHaveText("Tiến độ AI");
  await expect(
    page.getByText("Chưa có keyword nào được xử lý."),
  ).toBeVisible();
  await expect(page.getByText(leaveLine)).toHaveCount(0);
  await expect(page.getByRole("table")).toHaveCount(0);

  // In the alphabet the finished one comes first, on the page it comes last.
  const done = unique("A đã xong");
  const slow = unique("Z [slow] đang chạy");
  await addKeyword(page, done);
  await page.reload();
  await expect(progressRow(page, done)).toContainText("Tiến độ AI: Xong", runs);
  await expect(page.getByText(leaveLine)).toHaveCount(0);
  const slowId = await addKeyword(page, slow);
  await page.setViewportSize({ width: 375, height: 700 });
  await page.reload();

  const table = page.getByRole("table", { name: "Tiến độ AI" });
  const links = table.getByRole("link");
  await expect(links).toHaveText([slow, done]);
  await expect(progressRow(page, slow)).toContainText(unfinished);
  await expect(page.getByText(leaveLine)).toBeVisible();
  await expect(links.first()).toHaveAttribute("href", `/keywords/${slowId}`);
  await expect(table.getByRole("columnheader")).toHaveText([
    "Keyword",
    "Tiến độ AI",
    "Chi tiết",
  ]);
  await expect(table.getByRole("row")).toHaveCount(3);
  await expect(progressRow(page, slow).getByRole("cell")).toHaveCount(3);
  // Playwright infers roles from the tags, browsers drop them for blocks, so
  // the written roles are checked as well.
  const roles = await page
    .locator("main :is(table, thead, tbody, tr, th, td)")
    .evaluateAll((elements) =>
      elements.map(
        (el) => `${el.tagName.toLowerCase()}:${el.getAttribute("role")}`,
      ),
    );
  expect([...new Set(roles)].sort()).toEqual([
    "table:table",
    "tbody:rowgroup",
    "td:cell",
    "th:columnheader",
    "thead:rowgroup",
    "tr:row",
  ]);

  await expect(progressRow(page, slow)).toContainText("Tiến độ AI: Xong", runs);
  await expect(page.getByText(leaveLine)).toHaveCount(0);
});

test("Edits survive: an open category list keeps its choice", async ({
  page,
}) => {
  await signIn(page, await makeAccount([]));
  const category = await post(page, "/api/categories", { name: "Sinh học" });
  const id = await addKeyword(page, unique("[slow] Giữ lựa chọn"));
  await page.goto(`/keywords/${id}`);
  const section = page.getByRole("region", { name: "Category", exact: true });
  await section.getByRole("button", { name: "Đổi", exact: true }).click();
  const select = section.getByRole("combobox", { name: "Category" });
  await select.selectOption(category);
  await expect(definition(page)).toContainText(unfinished);
  await expect(select).toBeFocused();

  await expect(byAi(page)).toBeVisible(runs);

  await expect(select).toHaveValue(category);
  await expect(select).toBeFocused();
});

test("Edits survive: the add dialog keeps its text", async ({
  page,
  accountResearcher,
}) => {
  await signIn(page, accountResearcher);
  const text = unique("[slow] Đang gõ");
  await addKeyword(page, text);
  await page.goto("/library");
  await opener(page).click();
  await field(page).fill("đang gõ dở");
  // The page behind the dialog, which keeps it out of reach.
  const row = page.locator("main li").filter({ hasText: text });
  await expect(row).toContainText(unfinished);

  await expect(row).toContainText("Tiến độ AI: Xong", runs);

  await expect(page.getByRole("dialog")).toBeVisible();
  await expect(field(page)).toHaveValue("đang gõ dở");
  await expect(field(page)).toBeFocused();
});

test("Another account: its progress page shows only its own", async ({
  page,
  browser,
  accountResearcher,
}) => {
  await signIn(page, accountResearcher);
  const theirs = unique("[slow] Của riêng A");
  await addKeyword(page, theirs);
  await page.goto("/enrichment");
  await expect(progressRow(page, theirs)).toHaveCount(1);

  const context = await browser.newContext();
  const other = await context.newPage();
  await signIn(other, await makeAccount([]));
  const own = unique("Của B");
  await addKeyword(other, own);
  await other.goto("/enrichment");

  await expect(other.getByRole("table").getByRole("link")).toHaveText([own]);
  await expect(other.getByText(theirs)).toHaveCount(0);
  await context.close();
});

test("Announcement: a keyword's page says once that its run ended", async ({
  page,
  accountResearcher,
}) => {
  await signIn(page, accountResearcher);
  const id = await addKeyword(page, unique("[slow] Thông báo"));
  await page.goto(`/keywords/${id}`);
  const region = announcement(page);
  await expect(region).toHaveText("");
  await expect(definition(page)).toContainText(unfinished);
  // Records every text of this very element from now on.
  await region.evaluate((element) => {
    const said: string[] = [];
    Object.assign(window, { said });
    new MutationObserver(() => said.push(element.textContent ?? "")).observe(
      element,
      { childList: true, characterData: true, subtree: true },
    );
  });

  await expect(region).toHaveText("Tiến độ AI: Xong", runs);
  await expect(byAi(page)).toBeVisible();
  expect(
    await page.evaluate(() => (window as unknown as { said: string[] }).said),
  ).toEqual(["Tiến độ AI: Xong"]);
});

test("Announcement: the two lists have no live region", async ({
  page,
  accountResearcher,
}) => {
  await signIn(page, accountResearcher);
  const text = unique("[slow] Không thông báo");
  await addKeyword(page, text);

  await page.goto("/enrichment");
  await expect(progressRow(page, text)).toContainText(unfinished);
  await expect(announcement(page)).toHaveCount(0);
  await page.goto("/library");
  await expect(libraryRow(page, text)).toContainText(unfinished);
  await expect(announcement(page)).toHaveCount(0);

  await expect(libraryRow(page, text)).toContainText("Tiến độ AI: Xong", runs);
  await expect(announcement(page)).toHaveCount(0);
});

test("Nothing to ask: a finished library asks no progress", async ({ page }) => {
  await signIn(page, await makeAccount(["Chưa từng xử lý"]));
  const text = unique("Đã xong");
  await addKeyword(page, text);
  await page.goto("/library");
  await expect(libraryRow(page, text)).toContainText("Tiến độ AI: Xong", runs);

  const asked = watchQuestions(page);
  await page.goto("/library");
  // Enabled once the page's JavaScript runs.
  await expect(opener(page)).toBeEnabled();
  // Longer than the 3 s before a first question.
  await page.waitForTimeout(4000);

  expect(asked).toEqual([]);
});

test("Signed out: one refused question, then no more", async ({
  page,
  context,
  accountResearcher,
}) => {
  // A renewal still in flight would bring back the cookie cleared below.
  await page.route("**/api/auth/renew", (route) =>
    route.fulfill({ status: 204 }),
  );
  await signIn(page, accountResearcher);
  const text = unique("[slow] Hết phiên");
  await addKeyword(page, text);
  await page.goto("/library");
  await expect(opener(page)).toBeEnabled();
  await expect(libraryRow(page, text)).toContainText(unfinished);

  const refused = page.waitForResponse(
    (response: Response) =>
      isProgress(response.url()) && response.status() === 401,
  );
  await context.clearCookies();
  await refused;
  const asked = watchQuestions(page);
  // Two more periods of 3 s.
  await page.waitForTimeout(7000);

  expect(asked).toEqual([]);
  await expect(page).toHaveURL("/library");
});

test("Phone, 375 px: a 300-character keyword fits the three screens", async ({
  page,
}) => {
  await page.setViewportSize({ width: 375, height: 700 });
  await signIn(page, await makeAccount([]));
  const text = `[slow]${crypto.randomUUID().replaceAll("-", "")}`.padEnd(
    300,
    "x",
  );
  const id = await addKeyword(page, text);

  // While it runs.
  await page.goto("/library");
  await expect(libraryRow(page, text)).toContainText("Tiến độ AI:");
  await expectNoOverflow(page);
  await page.goto("/enrichment");
  await expect(progressRow(page, text)).toContainText("Tiến độ AI:");
  await expectNoOverflow(page);
  await page.goto(`/keywords/${id}`);
  await expect(definition(page)).toContainText("Tiến độ AI:");
  await expectNoOverflow(page);

  // When it has finished.
  await expect(byAi(page)).toBeVisible(runs);
  await expectNoOverflow(page);
  await page.goto("/enrichment");
  await expect(progressRow(page, text)).toContainText("Tiến độ AI: Xong");
  await expectNoOverflow(page);
  await page.goto("/library");
  await expect(libraryRow(page, text)).toContainText("Tiến độ AI: Xong");
  await expectNoOverflow(page);
});
