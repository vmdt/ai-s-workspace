import type { Locator, Page } from "@playwright/test";
import {
  clearCookiesAfterRenewal,
  expect,
  fillSignIn,
  signIn,
  test,
} from "./fixtures";

type Item = { id: string; name: string };

const notFoundText = "Không tìm thấy category này.";
const gone = "Mục này không còn nữa. Tải lại trang để xem danh sách mới.";
const duplicate = (kind: "category" | "tag") =>
  `Đã có ${kind} này. Tên không phân biệt chữ hoa và chữ thường.`;

/** The tests of a worker share an account, so each one uses its own names. */
const unique = (label: string) => `${label} ${crypto.randomUUID().slice(0, 8)}`;

const heading = (page: Page) => page.getByRole("heading", { level: 1 });
// The sections of the management page and of a keyword's page have these names.
const categorySection = (page: Page) =>
  page.getByRole("region", { name: "Category", exact: true });
const tagSection = (page: Page) =>
  page.getByRole("region", { name: "Tag", exact: true });
const sectionHeading = (section: Locator) =>
  section.getByRole("heading", { level: 2 });

const row = (section: Locator, name: string) =>
  section
    .getByRole("listitem")
    .filter({ has: section.page().getByText(name, { exact: true }) });
const button = (within: Locator | Page, name: string) =>
  within.getByRole("button", { name, exact: true });
const renameField = (page: Page, name: string) =>
  page.getByRole("textbox", { name: `Đổi tên ${name}`, exact: true });
const confirmation = (page: Page, text: string) =>
  page.getByRole("group", { name: text, exact: true });

const menuLink = (page: Page) =>
  page
    .getByRole("navigation", { name: "Chính" })
    .getByRole("link", { name: "Category và tag", exact: true });
const newCategory = (page: Page) => page.getByLabel("Tên category mới");
const newTag = (page: Page) => page.getByLabel("Tag mới", { exact: true });
const addTagSelect = (page: Page) =>
  page.getByLabel("Thêm tag", { exact: true });
const categorySelect = (page: Page) =>
  categorySection(page).getByRole("combobox", { name: "Category" });

async function openLists(page: Page): Promise<void> {
  await page.goto("/categories");
  // Enabled once the page's JavaScript runs.
  await expect(button(page, "Tạo category")).toBeEnabled();
}

async function openKeyword(page: Page, id: string): Promise<void> {
  await page.goto(`/keywords/${id}`);
  await expect(button(categorySection(page), "Đổi")).toBeEnabled();
}

/** Arranges data as the browser would, with the page's own session. */
async function call<T>(
  page: Page,
  method: string,
  path: string,
  body?: unknown,
): Promise<T> {
  const answer = await page.evaluate(
    async ({ method, path, body }) => {
      const response = await fetch(path, {
        method,
        headers: body ? { "content-type": "application/json" } : {},
        body: body ? JSON.stringify(body) : undefined,
      });
      return { status: response.status, text: await response.text() };
    },
    { method, path, body },
  );
  expect(answer.status, `${method} ${path}`).toBeLessThan(300);
  return (answer.text ? JSON.parse(answer.text) : null) as T;
}

const createCategory = (page: Page, name: string) =>
  call<Item>(page, "POST", "/api/categories", { name });
const createTag = (page: Page, name: string) =>
  call<Item>(page, "POST", "/api/tags", { name });
const setCategory = (page: Page, keywordId: string, categoryId: string) =>
  call(page, "PUT", `/api/keywords/${keywordId}/category`, {
    category_id: categoryId,
  });
const addTag = (page: Page, keywordId: string, tagId: string) =>
  call(page, "PUT", `/api/keywords/${keywordId}/tags/${tagId}`);

/** The changes the page sends from now on. */
function watchChanges(page: Page): string[] {
  const sent: string[] = [];
  page.on("request", (request) => {
    const { pathname } = new URL(request.url());
    if (request.method() === "GET" || !pathname.startsWith("/api/")) return;
    // The workspace renews the session on its own.
    if (pathname.startsWith("/api/auth/")) return;
    sent.push(`${request.method()} ${pathname} ${request.postData() ?? ""}`);
  });
  return sent;
}

function gate() {
  let open = () => {};
  const opened = new Promise<void>((resolve) => {
    open = resolve;
  });
  return { open, opened };
}

/** Holds back the data that a reload of the management page asks for. */
async function holdRefresh(page: Page) {
  const asked = gate();
  const answer = gate();
  const isLists = (url: URL) => url.pathname === "/categories";
  await page.route(isLists, async (route) => {
    const headers = route.request().headers();
    if (headers["rsc"] === "1" && !headers["next-router-prefetch"]) {
      asked.open();
      await answer.opened;
    }
    await route.fallback();
  });
  return {
    asked: asked.opened,
    async release() {
      answer.open();
      await page.unroute(isLists);
    },
  };
}

async function tabTo(page: Page, target: Locator): Promise<void> {
  await expect(target).toBeEnabled();
  for (let i = 0; i < 80; i++) {
    if (await target.evaluate((el) => el === document.activeElement)) break;
    await page.keyboard.press("Tab");
  }
  await expect(target).toBeFocused();
}

test("AC1: a new category, given to a keyword, lists it", async ({
  page,
  accountOrganizer,
}) => {
  await signIn(page, accountOrganizer);
  const keyword = accountOrganizer.keywords[0];
  const name = unique("Philosophy");
  await openLists(page);
  await expect(menuLink(page)).toHaveAttribute("aria-current", "page");

  await newCategory(page).fill(name);
  await button(page, "Tạo category").click();
  await expect(row(categorySection(page), name)).toContainText("0 keyword");
  await expect(newCategory(page)).toHaveValue("");

  await openKeyword(page, keyword.id);
  await button(categorySection(page), "Đổi").click();
  await categorySelect(page).selectOption({ label: name });
  await button(categorySection(page), "Lưu").click();
  await categorySection(page).getByRole("link", { name, exact: true }).click();

  await expect(heading(page)).toHaveText(name);
  await expect(menuLink(page)).toHaveAttribute("aria-current", "page");
  await expect(
    page.getByRole("main").getByRole("link", { name: keyword.text }),
  ).toHaveAttribute("href", `/keywords/${keyword.id}`);

  await openLists(page);
  await expect(row(categorySection(page), name)).toContainText("1 keyword");
});

test("AC2: a name that differs only in case is refused", async ({
  page,
  accountOrganizer,
}) => {
  await signIn(page, accountOrganizer);
  const name = unique("Philosophy");
  await createCategory(page, name);
  await openLists(page);

  await newCategory(page).fill(name.toLowerCase());
  await newCategory(page).press("Enter");

  await expect(categorySection(page).getByRole("alert")).toHaveText(
    duplicate("category"),
  );
  await expect(newCategory(page)).toHaveValue(name.toLowerCase());
  await expect(newCategory(page)).toBeFocused();
  await expect(row(categorySection(page), name)).toHaveCount(1);
});

test("AC3: deleting a category keeps its keywords", async ({
  page,
  accountOrganizer,
}) => {
  await signIn(page, accountOrganizer);
  const name = unique("Sẽ xóa");
  const category = await createCategory(page, name);
  for (const { id } of accountOrganizer.keywords.slice(0, 5)) {
    await setCategory(page, id, category.id);
  }
  await openLists(page);
  const count = row(categorySection(page), "Chưa phân loại").getByText(
    /^\d+ keyword$/,
  );
  const before = parseInt(await count.innerText(), 10);

  await button(row(categorySection(page), name), "Xóa").click();
  await expect(
    confirmation(
      page,
      "5 keyword sẽ chuyển sang Chưa phân loại, không bị xóa.",
    ),
  ).toBeVisible();
  await button(page, "Xóa category").click();

  await expect(row(categorySection(page), name)).toHaveCount(0);
  await expect(count).toHaveText(`${before + 5} keyword`);
  await page.goto("/library");
  await expect(
    page.getByRole("main").getByRole("listitem").getByRole("link"),
  ).toHaveText(accountOrganizer.keywords.map(({ text }) => text));
});

test("Tags: create, add, remove, rename and delete", async ({
  page,
  accountOrganizer,
}) => {
  // Many steps: together they can pass 10 s on a loaded machine.
  test.slow();
  await signIn(page, accountOrganizer);
  const [first, second] = accountOrganizer.keywords;
  const name = unique("Ôn thi");
  const renamed = unique("Ôn lại");
  await openLists(page);

  await newTag(page).fill(name);
  await button(page, "Tạo tag").click();
  await expect(row(tagSection(page), name)).toContainText("0 keyword");

  await openKeyword(page, second.id);
  await addTagSelect(page).selectOption({ label: name });
  await button(tagSection(page), "Thêm").click();
  await expect(row(tagSection(page), name)).toBeVisible();
  await button(page, `Gỡ tag ${name}`).click();
  await expect(row(tagSection(page), name)).toHaveCount(0);

  await openLists(page);
  await button(row(tagSection(page), name), "Đổi tên").click();
  await renameField(page, name).fill(renamed);
  await renameField(page, name).press("Enter");
  await expect(row(tagSection(page), renamed)).toBeVisible();
  await expect(row(tagSection(page), name)).toHaveCount(0);

  await button(row(tagSection(page), renamed), "Xóa").click();
  await expect(
    confirmation(page, "Tag này chưa gắn với keyword nào."),
  ).toBeVisible();
  await button(page, "Xóa tag").click();
  await expect(row(tagSection(page), renamed)).toHaveCount(0);

  const used = await createTag(page, unique("Đang dùng"));
  await addTag(page, first.id, used.id);
  await addTag(page, second.id, used.id);
  await openLists(page);
  await button(row(tagSection(page), used.name), "Xóa").click();
  await expect(
    confirmation(
      page,
      "Tag sẽ được gỡ khỏi 2 keyword. Keyword không bị xóa.",
    ),
  ).toBeVisible();
  await button(page, "Xóa tag").click();
  await expect(row(tagSection(page), used.name)).toHaveCount(0);

  await openKeyword(page, second.id);
  await expect(heading(page)).toHaveText(second.text);
  await expect(row(tagSection(page), used.name)).toHaveCount(0);
});

test("Last tag: the form goes and the heading has the focus", async ({
  page,
  accountOrganizer,
}) => {
  await signIn(page, accountOrganizer);
  const keyword = accountOrganizer.keywords[2];
  const { items } = await call<{ items: Item[] }>(page, "GET", "/api/tags");
  for (const { id } of items) await addTag(page, keyword.id, id);
  const last = await createTag(page, unique("Cuối cùng"));
  await openKeyword(page, keyword.id);
  await expect(addTagSelect(page).locator("option")).toHaveText([last.name]);

  await button(tagSection(page), "Thêm").click();

  await expect(row(tagSection(page), last.name)).toBeVisible();
  await expect(addTagSelect(page)).toHaveCount(0);
  await expect(button(tagSection(page), "Thêm")).toHaveCount(0);
  await expect(sectionHeading(tagSection(page))).toBeFocused();
});

test("Reserved name: no category is called like the uncategorized", async ({
  page,
  accountOrganizer,
}) => {
  await signIn(page, accountOrganizer);
  await openLists(page);
  const sent = watchChanges(page);

  await newCategory(page).fill("chưa phân loại");
  await newCategory(page).press("Enter");

  await expect(categorySection(page).getByRole("alert")).toHaveText(
    duplicate("category"),
  );
  await expect(newCategory(page)).toHaveValue("chưa phân loại");
  await expect(newCategory(page)).toBeFocused();
  expect(sent).toEqual([]);
});

test("Enter twice creates one category", async ({
  page,
  accountOrganizer,
}) => {
  await signIn(page, accountOrganizer);
  const name = unique("Hai lần");
  await openLists(page);
  const sent = watchChanges(page);
  const save = gate();
  await page.route("**/api/categories", async (route) => {
    await save.opened;
    await route.continue();
  });
  await newCategory(page).fill(name);
  try {
    await newCategory(page).press("Enter");
    await newCategory(page).press("Enter");
  } finally {
    save.open();
  }

  await expect(row(categorySection(page), name)).toHaveCount(1);
  await expect(button(page, "Tạo category")).toBeEnabled();
  await expect(categorySection(page).getByRole("alert")).toHaveCount(0);
  expect(sent).toHaveLength(1);
});

test("Slow refresh: controls wait for the new list", async ({
  page,
  accountOrganizer,
}) => {
  await signIn(page, accountOrganizer);
  const old = unique("Cũ");
  const renamed = unique("Đổi chậm");
  const created = unique("Tạo chậm");
  await createCategory(page, old);
  await openLists(page);
  const section = categorySection(page);

  let refresh = await holdRefresh(page);
  await newCategory(page).fill(created);
  await button(page, "Tạo category").click();
  await refresh.asked;
  await expect(button(page, "Tạo category")).toBeDisabled();
  await expect(newCategory(page)).not.toBeEditable();
  await expect(row(section, created)).toHaveCount(0);
  await refresh.release();
  await expect(row(section, created)).toBeVisible();
  await expect(button(page, "Tạo category")).toBeEnabled();

  refresh = await holdRefresh(page);
  await button(row(section, old), "Đổi tên").click();
  await renameField(page, old).fill(renamed);
  await renameField(page, old).press("Enter");
  await refresh.asked;
  await expect(button(section, "Lưu")).toBeDisabled();
  await expect(button(section, "Hủy")).toBeDisabled();
  await expect(row(section, renamed)).toHaveCount(0);
  await refresh.release();
  await expect(row(section, renamed)).toBeVisible();

  refresh = await holdRefresh(page);
  await button(row(section, renamed), "Xóa").click();
  await button(page, "Xóa category").click();
  await refresh.asked;
  await expect(button(row(section, renamed), "Xóa category")).toBeDisabled();
  await expect(button(row(section, renamed), "Xóa")).toBeDisabled();
  await expect(button(row(section, renamed), "Đổi tên")).toBeDisabled();
  await refresh.release();
  await expect(row(section, renamed)).toHaveCount(0);
});

test("Cancelling a rename or a deletion changes nothing", async ({
  page,
  accountOrganizer,
}) => {
  await signIn(page, accountOrganizer);
  const name = unique("Giữ lại");
  await createCategory(page, name);
  await openLists(page);
  const sent = watchChanges(page);
  const item = row(categorySection(page), name);

  await button(item, "Đổi tên").click();
  await expect(renameField(page, name)).toBeFocused();
  await renameField(page, name).fill("Tên khác");
  // Safari ends a composition first, so only keyCode 229 marks its Escape.
  const unhandled = await renameField(page, name).evaluate((el) =>
    el.dispatchEvent(
      new KeyboardEvent("keydown", {
        key: "Escape",
        keyCode: 229,
        isComposing: false,
        bubbles: true,
        cancelable: true,
      }),
    ),
  );
  expect(unhandled).toBe(true);
  await expect(renameField(page, name)).toHaveValue("Tên khác");
  await renameField(page, name).press("Escape");
  await expect(renameField(page, name)).toHaveCount(0);
  await expect(item).toBeVisible();
  await expect(button(item, "Đổi tên")).toBeFocused();

  await button(item, "Xóa").click();
  await expect(button(item, "Hủy")).toBeFocused();
  await button(item, "Hủy").click();
  await expect(button(item, "Xóa category")).toHaveCount(0);
  await expect(button(item, "Xóa")).toBeFocused();

  expect(sent).toEqual([]);
});

test("One confirmation is open at a time, a rename stays", async ({
  page,
  accountOrganizer,
}) => {
  await signIn(page, accountOrganizer);
  const first = await createCategory(page, unique("Một"));
  const second = await createCategory(page, unique("Hai"));
  const tag = await createTag(page, unique("Ba"));
  await openLists(page);
  const groups = page.getByRole("main").getByRole("group");

  await button(row(categorySection(page), second.name), "Đổi tên").click();
  await renameField(page, second.name).fill("đang gõ dở");
  await button(row(categorySection(page), first.name), "Xóa").click();
  await expect(groups).toHaveCount(1);
  await button(row(tagSection(page), tag.name), "Xóa").click();

  await expect(groups).toHaveCount(1);
  await expect(button(row(tagSection(page), tag.name), "Xóa tag")).toBeVisible();
  await expect(button(page, "Xóa category")).toHaveCount(0);
  await expect(renameField(page, second.name)).toHaveValue("đang gõ dở");
});

test("Changing a category is sent only by Lưu", async ({
  page,
  accountOrganizer,
}) => {
  await signIn(page, accountOrganizer);
  const keyword = accountOrganizer.keywords[3];
  const category = await createCategory(page, unique("Khí hậu"));
  // No spaces, so that typing picks the option in the list.
  const other = await createCategory(
    page,
    `m${crypto.randomUUID().slice(0, 8)}`,
  );
  await setCategory(page, keyword.id, category.id);
  await openKeyword(page, keyword.id);
  await button(categorySection(page), "Đổi").click();
  await expect(categorySelect(page)).toBeFocused();
  await expect(categorySelect(page)).toHaveValue(category.id);
  const sent = watchChanges(page);

  for (const key of ["ArrowDown", "ArrowDown", "ArrowUp"]) {
    await page.keyboard.press(key);
  }
  expect(sent).toEqual([]);
  // Headless Chromium on macOS keeps the value on arrow keys, so type as well:
  // that changes it from the keyboard, as the arrows do on other systems.
  await page.keyboard.type(other.name);
  await expect(categorySelect(page)).toHaveValue(other.id);
  expect(sent).toEqual([]);
  await categorySelect(page).selectOption({ label: "Chưa phân loại" });
  expect(sent).toEqual([]);
  await button(categorySection(page), "Lưu").click();

  await expect(categorySelect(page)).toHaveCount(0);
  await expect(
    categorySection(page).getByText("Chưa phân loại", { exact: true }),
  ).toBeVisible();
  await expect(categorySection(page).getByRole("link")).toHaveCount(0);
  expect(sent).toEqual([
    `PUT /api/keywords/${keyword.id}/category {"category_id":null}`,
  ]);
  await page.goto(`/categories/${category.id}`);
  await expect(
    page.getByText("Chưa có keyword nào trong category này."),
  ).toBeVisible();
});

test("Stale page: renaming what another tab deleted", async ({
  page,
  context,
  accountOrganizer,
}) => {
  await signIn(page, accountOrganizer);
  const name = unique("Tab cũ");
  await createCategory(page, name);
  await openLists(page);
  const other = await context.newPage();
  await openLists(other);
  await button(row(categorySection(other), name), "Xóa").click();
  await button(other, "Xóa category").click();
  await expect(row(categorySection(other), name)).toHaveCount(0);

  await page.bringToFront();
  await button(row(categorySection(page), name), "Đổi tên").click();
  await renameField(page, name).fill(unique("Tên mới"));
  await renameField(page, name).press("Enter");

  await expect(categorySection(page).getByRole("alert")).toHaveText(gone);
});

test("Deleted category's page: Back does not show an old copy", async ({
  page,
  accountOrganizer,
}) => {
  await signIn(page, accountOrganizer);
  const name = unique("Đã mở");
  const category = await createCategory(page, name);
  await openLists(page);
  const back = page.getByRole("link", { name: "Về category và tag" });
  await categorySection(page).getByRole("link", { name, exact: true }).click();
  await expect(heading(page)).toHaveText(name);
  await back.click();
  await expect(page).toHaveURL("/categories");
  await button(row(categorySection(page), name), "Xóa").click();
  await button(page, "Xóa category").click();
  await expect(row(categorySection(page), name)).toHaveCount(0);

  await page.goBack();

  await expect(page).toHaveURL(`/categories/${category.id}`);
  await expect(page.getByText(notFoundText)).toBeVisible();
  await expect(back).toHaveAttribute("href", "/categories");
});

test("Failed save: the text is kept for the next try", async ({
  page,
  accountOrganizer,
}) => {
  await signIn(page, accountOrganizer);
  const name = unique("Mất mạng");
  await openLists(page);
  await page.route("**/api/categories", (route) => route.abort());

  await newCategory(page).fill(name);
  await newCategory(page).press("Enter");

  await expect(categorySection(page).getByRole("alert")).toHaveText(
    "Chưa lưu được thay đổi. Kiểm tra kết nối rồi thử lại.",
  );
  await expect(newCategory(page)).toHaveValue(name);
  await expect(newCategory(page)).toBeFocused();

  await page.unroute("**/api/categories");
  await page.keyboard.press("Enter");
  await expect(row(categorySection(page), name)).toHaveCount(1);
  await expect(categorySection(page).getByRole("alert")).toHaveCount(0);
});

test("Expired session: signing in again lets the save through", async ({
  page,
  context,
  accountOrganizer,
}) => {
  await signIn(page, accountOrganizer);
  const name = unique("Hết phiên");
  await clearCookiesAfterRenewal(page, async () => {
    await openLists(page);
    await newCategory(page).fill(name);
  });

  await newCategory(page).press("Enter");

  const error = categorySection(page).getByRole("alert");
  await expect(error).toHaveText(
    "Phiên đăng nhập đã hết hạn. Đăng nhập lại rồi thử lại.",
  );
  await expect(newCategory(page)).toHaveValue(name);
  const [tab] = await Promise.all([
    context.waitForEvent("page"),
    error.getByRole("link", { name: "Đăng nhập lại" }).click(),
  ]);
  await fillSignIn(tab, accountOrganizer.email, accountOrganizer.password);
  await tab.waitForURL("**/categories");

  await page.bringToFront();
  await expect(newCategory(page)).toHaveValue(name);
  await newCategory(page).press("Enter");
  await expect(row(categorySection(page), name)).toBeVisible();
});

test("Another account: its category looks like a missing one", async ({
  page,
  browser,
  accountOrganizer,
  accountB,
}) => {
  const otherContext = await browser.newContext();
  const theirs = await otherContext.newPage();
  await signIn(theirs, accountB);
  const category = await createCategory(theirs, unique("Của riêng B"));
  await theirs.goto(`/categories/${category.id}`);
  await expect(heading(theirs)).toHaveText(category.name);
  await otherContext.close();
  await signIn(page, accountOrganizer);

  const bodies: string[] = [];
  for (const id of [category.id, crypto.randomUUID(), "abc"]) {
    const response = await page.goto(`/categories/${id}`);
    expect(response?.status()).toBe(404);
    await expect(page.getByText(notFoundText)).toBeVisible();
    await expect(
      page.getByRole("link", { name: "Về category và tag" }),
    ).toHaveAttribute("href", "/categories");
    bodies.push(await page.locator("body").innerText());
  }
  expect(new Set(bodies).size).toBe(1);
  expect(bodies[0]).not.toContain(category.name);
});

test("Sign-in return: a category's address survives signing in", async ({
  page,
  accountOrganizer,
}) => {
  await signIn(page, accountOrganizer);
  const category = await createCategory(page, unique("Quay về"));
  await clearCookiesAfterRenewal(page, () => openLists(page));

  await page.goto(`/categories/${category.id}`);
  await expect(page).toHaveURL(
    `/sign-in?next=%2Fcategories%2F${category.id}`,
  );
  await fillSignIn(page, accountOrganizer.email, accountOrganizer.password);

  await expect(page).toHaveURL(`/categories/${category.id}`);
  await expect(heading(page)).toHaveText(category.name);
});

test("Keyboard alone: create, rename, assign, tag and delete", async ({
  page,
  accountOrganizer,
}) => {
  // Many steps: together they can pass 10 s on a loaded machine.
  test.slow();
  await signIn(page, accountOrganizer);
  const keyword = accountOrganizer.keywords[4];
  // No spaces, so that typing picks the option in a list.
  const word = (start: string) => start + crypto.randomUUID().slice(0, 8);
  const name = word("k");
  const renamed = word("q");
  const tag = await createTag(page, word("z"));
  // So that the list of tags stays after the first one is added.
  await createTag(page, word("y"));
  await openLists(page);

  await tabTo(page, newCategory(page));
  await page.keyboard.type(name);
  await page.keyboard.press("Enter");
  await expect(row(categorySection(page), name)).toBeVisible();
  await expect(newCategory(page)).toHaveValue("");
  await expect(newCategory(page)).toBeFocused();

  await tabTo(page, button(row(categorySection(page), name), "Đổi tên"));
  await page.keyboard.press("Enter");
  await expect(renameField(page, name)).toBeFocused();
  await page.keyboard.type(renamed);
  await page.keyboard.press("Enter");
  const item = row(categorySection(page), renamed);
  await expect(button(item, "Đổi tên")).toBeFocused();

  await openKeyword(page, keyword.id);
  await tabTo(page, button(categorySection(page), "Đổi"));
  await page.keyboard.press("Enter");
  await expect(categorySelect(page)).toBeFocused();
  await page.keyboard.type(renamed);
  await expect(categorySelect(page).locator("option:checked")).toHaveText(
    renamed,
  );
  await page.keyboard.press("Tab");
  await expect(button(categorySection(page), "Lưu")).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(
    categorySection(page).getByRole("link", { name: renamed }),
  ).toBeVisible();
  await expect(button(categorySection(page), "Đổi")).toBeFocused();

  await tabTo(page, addTagSelect(page));
  await page.keyboard.type(tag.name);
  await expect(addTagSelect(page).locator("option:checked")).toHaveText(
    tag.name,
  );
  await page.keyboard.press("Tab");
  await expect(button(tagSection(page), "Thêm")).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(row(tagSection(page), tag.name)).toBeVisible();
  await expect(addTagSelect(page)).toBeFocused();

  await page.keyboard.press("Shift+Tab");
  await expect(button(page, `Gỡ tag ${tag.name}`)).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(row(tagSection(page), tag.name)).toHaveCount(0);
  await expect(sectionHeading(tagSection(page))).toBeFocused();

  await openLists(page);
  await tabTo(page, button(item, "Xóa"));
  await page.keyboard.press("Enter");
  await expect(button(item, "Hủy")).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(button(item, "Xóa category")).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(item).toHaveCount(0);
  await expect(sectionHeading(categorySection(page))).toBeFocused();
});

test("Phone, 375 px: long names fit every screen", async ({
  page,
  accountOrganizer,
}) => {
  await page.setViewportSize({ width: 375, height: 700 });
  await signIn(page, accountOrganizer);
  const keyword = accountOrganizer.keywords[5];
  const long = (start: string) =>
    (start + crypto.randomUUID().slice(0, 8)).padEnd(50, "x");
  const category = await createCategory(page, long("Category"));
  const tag = await createTag(page, long("Assigned"));
  await createTag(page, long("Free"));
  await setCategory(page, keyword.id, category.id);
  await addTag(page, keyword.id, tag.id);
  const expectNoOverflow = async () => {
    const { scrollWidth, clientWidth } = await page.evaluate(() => ({
      scrollWidth: document.documentElement.scrollWidth,
      clientWidth: document.documentElement.clientWidth,
    }));
    expect(scrollWidth).toBe(clientWidth);
  };

  await openLists(page);
  await expect(row(categorySection(page), category.name)).toBeVisible();
  await expectNoOverflow();
  await button(row(categorySection(page), category.name), "Đổi tên").click();
  await expect(renameField(page, category.name)).toBeVisible();
  await expectNoOverflow();
  await button(row(tagSection(page), tag.name), "Xóa").click();
  await expect(button(page, "Xóa tag")).toBeVisible();
  await expectNoOverflow();
  await renameField(page, category.name).press("Escape");
  await button(row(categorySection(page), category.name), "Xóa").click();
  await expect(button(page, "Xóa category")).toBeVisible();
  await expectNoOverflow();

  await page.goto(`/categories/${category.id}`);
  await expect(heading(page)).toHaveText(category.name);
  await expectNoOverflow();

  await openKeyword(page, keyword.id);
  await expect(row(tagSection(page), tag.name)).toBeVisible();
  await expectNoOverflow();
  await button(categorySection(page), "Đổi").click();
  await expect(categorySelect(page)).toBeVisible();
  await expectNoOverflow();
});
