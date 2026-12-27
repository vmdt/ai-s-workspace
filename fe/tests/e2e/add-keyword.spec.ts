import type { Locator, Page } from "@playwright/test";
import {
  expect,
  fillSignIn,
  signIn,
  test,
  type TestAccount,
} from "./fixtures";

const opener = (page: Page) =>
  page.getByRole("button", { name: "Thêm keyword" });
const dialog = (page: Page) => page.getByRole("dialog");
const field = (page: Page) => page.getByLabel("Keyword hoặc liên kết");
// Scoped to the dialog: Next.js has an alert of its own in every page.
const error = (page: Page) => dialog(page).getByRole("alert");
const status = (page: Page) => page.getByRole("status");
const confirmation = (page: Page) => status(page).locator("p");
const rows = (page: Page) => page.getByRole("main").getByRole("listitem");
const heading = (page: Page) => page.getByRole("heading", { level: 1 });

const isSave = "**/api/keywords";
const added = (text: string) => `Đã thêm “${text}”.`;
/** The tests of a worker share an account, so each one uses its own texts. */
const unique = (label: string) => `${label} ${crypto.randomUUID().slice(0, 8)}`;

const today = () =>
  new Intl.DateTimeFormat("vi-VN", {
    dateStyle: "medium",
    timeZone: "Asia/Ho_Chi_Minh",
  }).format(new Date());

async function openWith(page: Page, text: string): Promise<void> {
  await opener(page).click();
  await field(page).fill(text);
}

async function add(page: Page, text: string): Promise<void> {
  await openWith(page, text);
  await field(page).press("Enter");
  await expect(confirmation(page)).toHaveText(added(text));
}

/** The requests that save a keyword, as they are sent. */
function watchSaves(page: Page): string[] {
  const saves: string[] = [];
  page.on("request", (request) => {
    const { pathname } = new URL(request.url());
    if (request.method() === "POST" && pathname === "/api/keywords") {
      saves.push(request.postData() ?? "");
    }
  });
  return saves;
}

/** Holds back the answer to a save until the returned function is called. */
async function holdSaves(page: Page): Promise<() => void> {
  let release = () => {};
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route(isSave, async (route) => {
    await held;
    await route.continue();
  });
  return release;
}

async function openKeyword(page: Page, account: TestAccount): Promise<void> {
  await page.goto(`/keywords/${account.keywords[0].id}`);
  await expect(heading(page)).toHaveText(account.keywords[0].text);
}

async function tabTo(page: Page, target: Locator): Promise<void> {
  for (let i = 0; i < 10; i++) {
    await page.keyboard.press("Tab");
    if (await target.evaluate((el) => el === document.activeElement)) break;
  }
  await expect(target).toBeFocused();
}

test("AC1: Enter adds a keyword to the top of the library", async ({
  page,
  accountWriter,
}) => {
  await signIn(page, accountWriter);
  // Lost by a full page load.
  await page.evaluate(() => document.body.setAttribute("data-same", "page"));
  const text = unique("Trí nhớ");
  const before = today();

  await add(page, text);

  await expect(rows(page).first()).toContainText(text);
  await expect(rows(page).first()).toContainText("New");
  await expect(rows(page).first()).toContainText(
    new RegExp(`${before}|${today()}`),
  );
  await expect(page.locator("body")).toHaveAttribute("data-same", "page");
  await expect(dialog(page)).toBeHidden();
  await expect(status(page).getByRole("link")).toHaveCount(0);
});

test("AC1: adding from a keyword's page", async ({ page, accountWriter }) => {
  await signIn(page, accountWriter);
  await openKeyword(page, accountWriter);
  const url = page.url();
  const text = unique("Từ trang chi tiết");

  await add(page, text);

  expect(page.url()).toBe(url);
  await status(page)
    .getByRole("link", { name: "Xem trong thư viện" })
    .click();
  await expect(page).toHaveURL("/library");
  await expect(rows(page).first()).toContainText(text);
});

test("Back shows the new keyword", async ({ page, accountWriter }) => {
  await signIn(page, accountWriter);
  const { id, text: existing } = accountWriter.keywords[0];
  await page.getByRole("link", { name: existing, exact: true }).click();
  await expect(page).toHaveURL(`/keywords/${id}`);
  await expect(heading(page)).toHaveText(existing);
  const text = unique("Quay lại");
  await add(page, text);

  await page.goBack();

  await expect(page).toHaveURL("/library");
  await expect(rows(page).first()).toContainText(text);
});

test("AC2: only spaces are not sent", async ({ page, accountWriter }) => {
  await signIn(page, accountWriter);
  const saves = watchSaves(page);
  await openWith(page, "   ");

  await field(page).press("Enter");

  await expect(error(page)).toHaveText("Nhập keyword hoặc liên kết.");
  await expect(field(page)).toBeFocused();
  expect(saves).toEqual([]);
});

test("a text that is too long is kept whole", async ({
  page,
  accountWriter,
}) => {
  await signIn(page, accountWriter);
  const saves = watchSaves(page);
  const text = "a".repeat(301);
  await openWith(page, text);

  await field(page).press("Enter");

  await expect(error(page)).toHaveText("Keyword dài tối đa 300 ký tự.");
  await expect(field(page)).toHaveValue(text);
  expect(saves).toEqual([]);
});

test("AC3: a failed save keeps the text", async ({ page, accountWriter }) => {
  await signIn(page, accountWriter);
  const text = unique("Mất mạng");
  await page.route(isSave, (route) => route.abort());
  await openWith(page, text);

  await field(page).press("Enter");

  await expect(error(page)).toHaveText(
    "Chưa lưu được. Kiểm tra kết nối rồi thử lại.",
  );
  await expect(field(page)).toHaveValue(text);
  await expect(field(page)).toBeFocused();

  await page.unroute(isSave);
  await page.keyboard.press("Enter");
  await expect(confirmation(page)).toHaveText(added(text));
  await expect(rows(page).filter({ hasText: text })).toHaveCount(1);
});

test("a refused text is kept", async ({ page, accountWriter }) => {
  await signIn(page, accountWriter);
  const text = unique("Bị từ chối");
  await page.route(isSave, (route) =>
    route.fulfill({
      status: 422,
      json: { error: { code: "INVALID_INPUT", message: "Refused" } },
    }),
  );
  await openWith(page, text);

  await field(page).press("Enter");

  await expect(error(page)).toHaveText(
    "Nội dung này có ký tự không dùng được. Sửa lại rồi thử lại.",
  );
  await expect(field(page)).toHaveValue(text);
});

test("an expired session keeps the text until the next sign-in", async ({
  page,
  context,
  accountWriter,
}) => {
  await signIn(page, accountWriter);
  const text = unique("Hết phiên");
  await openWith(page, text);
  await context.clearCookies();

  await field(page).press("Enter");

  await expect(error(page)).toHaveText(
    "Phiên đăng nhập đã hết hạn. Đăng nhập lại rồi thử lại.",
  );
  await expect(field(page)).toHaveValue(text);
  const [tab] = await Promise.all([
    context.waitForEvent("page"),
    error(page).getByRole("link", { name: "Đăng nhập lại" }).click(),
  ]);
  await fillSignIn(tab, accountWriter.email, accountWriter.password);
  await tab.waitForURL("**/library");

  await page.bringToFront();
  await expect(field(page)).toHaveValue(text);
  await field(page).press("Enter");
  await expect(confirmation(page)).toHaveText(added(text));
  await expect(rows(page).first()).toContainText(text);
});

test("Enter twice saves once", async ({ page, accountWriter }) => {
  await signIn(page, accountWriter);
  const saves = watchSaves(page);
  const text = unique("Enter hai lần");
  await openWith(page, text);
  const release = await holdSaves(page);
  try {
    await field(page).press("Enter");
    await field(page).press("Enter");
  } finally {
    release();
  }

  await expect(confirmation(page)).toHaveText(added(text));
  await expect(rows(page).filter({ hasText: text })).toHaveCount(1);
  expect(saves).toHaveLength(1);
});

test("while saving, nothing changes and the dialog stays", async ({
  page,
  accountWriter,
}) => {
  await signIn(page, accountWriter);
  const text = unique("Đang lưu");
  await openWith(page, text);
  const release = await holdSaves(page);
  try {
    await field(page).press("Enter");
    await expect(
      dialog(page).getByRole("button", { name: "Đang thêm…" }),
    ).toBeDisabled();

    await page.keyboard.type("xyz");
    await expect(field(page)).toHaveValue(text);
    await page.keyboard.press("Escape");
    await page.keyboard.press("Escape");
    await expect(dialog(page)).toBeVisible();
  } finally {
    release();
  }

  await expect(confirmation(page)).toHaveText(added(text));
  await expect(dialog(page)).toBeHidden();
});

test("closing empties the dialog, the backdrop does not close it", async ({
  page,
  accountWriter,
}) => {
  await signIn(page, accountWriter);
  const closers = [
    () => page.keyboard.press("Escape"),
    () => dialog(page).getByRole("button", { name: "Đóng" }).click(),
  ];
  for (const close of closers) {
    await openWith(page, "chưa lưu");
    await close();
    await expect(dialog(page)).toBeHidden();
    await expect(opener(page)).toBeFocused();
    await opener(page).click();
    await expect(field(page)).toHaveValue("");
    await page.keyboard.press("Escape");
    await expect(dialog(page)).toBeHidden();
  }

  await openWith(page, "vẫn còn");
  await page.mouse.click(5, 5);
  await expect(dialog(page)).toBeVisible();
  await expect(field(page)).toHaveValue("vẫn còn");
  await expect(field(page)).toBeFocused();
});

test("adds with the keyboard alone", async ({ page, accountWriter }) => {
  await signIn(page, accountWriter);
  await expect(opener(page)).toBeEnabled();
  await tabTo(page, opener(page));
  await page.keyboard.press("Enter");
  await expect(field(page)).toBeFocused();

  // The page behind the dialog never gets the focus, in either direction.
  for (const key of ["Tab", "Shift+Tab"]) {
    for (let i = 0; i < 6; i++) {
      await page.keyboard.press(key);
      const behind = await page.evaluate(() => {
        const focused = document.activeElement;
        if (!focused || focused === document.body) return null;
        return focused.closest("dialog") ? null : focused.outerHTML;
      });
      expect(behind).toBeNull();
    }
  }
  for (let i = 0; i < 6; i++) {
    if (await field(page).evaluate((el) => el === document.activeElement)) break;
    await page.keyboard.press("Tab");
  }
  await expect(field(page)).toBeFocused();

  const text = unique("Bàn phím");
  await page.keyboard.type(text);
  await page.keyboard.press("Enter");
  await expect(confirmation(page)).toHaveText(added(text));
  await expect(opener(page)).toBeFocused();

  await tabTo(page, status(page).getByRole("button", { name: "Đóng" }));
  await page.keyboard.press("Enter");
  await expect(confirmation(page)).toHaveCount(0);
  await expect(opener(page)).toBeFocused();
});

test("a link can be opened, a script address cannot", async ({
  page,
  accountWriter,
}) => {
  await signIn(page, accountWriter);
  const address = `https://example.com/${crypto.randomUUID()}/${"bai-viet-".repeat(20)}?trang=1&muc=2`;

  await add(page, address);

  const row = rows(page).first();
  await expect(row.getByRole("link")).toHaveText(address);
  await expect(row).toContainText("New");
  const lines = await row
    .getByText(address)
    .evaluate(
      (el) =>
        el.getBoundingClientRect().height /
        parseFloat(getComputedStyle(el).lineHeight),
    );
  expect(Math.round(lines)).toBe(1);

  await row.getByRole("link").click();
  await expect(heading(page)).toHaveText(address);
  const open = page.getByRole("link", { name: "Mở liên kết" });
  await expect(open).toHaveAttribute("href", address);
  await expect(open).toHaveAttribute("target", "_blank");
  await expect(open).toHaveAttribute("rel", /\bnoopener\b/);

  const script = `javascript:alert(1)//${crypto.randomUUID()}`;
  await page.goto("/library");
  await add(page, script);
  await rows(page).first().getByRole("link", { name: script }).click();
  await expect(heading(page)).toHaveText(script);
  await expect(open).toHaveCount(0);
  await expect(page.locator('a[href^="javascript:" i]')).toHaveCount(0);
});

test("long texts fit a phone", async ({ page, accountWriter }) => {
  await page.setViewportSize({ width: 375, height: 700 });
  await signIn(page, accountWriter);
  const expectNoOverflow = async () => {
    const { scrollWidth, clientWidth } = await page.evaluate(() => ({
      scrollWidth: document.documentElement.scrollWidth,
      clientWidth: document.documentElement.clientWidth,
    }));
    expect(scrollWidth).toBe(clientWidth);
  };
  const expectClearOfOpener = async () => {
    const card = (await status(page).locator(":scope > div").boundingBox())!;
    const button = (await opener(page).boundingBox())!;
    const overlaps =
      card.x < button.x + button.width &&
      button.x < card.x + card.width &&
      card.y < button.y + button.height &&
      button.y < card.y + card.height;
    expect(overlaps).toBe(false);
  };

  await openWith(page, "a".repeat(301));
  await field(page).press("Enter");
  await expect(error(page)).toBeVisible();
  await expectNoOverflow();
  await page.keyboard.press("Escape");

  const keyword = unique("Dài").padEnd(300, "x");
  await add(page, keyword);
  await expect(rows(page).first()).toContainText(keyword);
  await expectNoOverflow();
  await expectClearOfOpener();

  const link = `https://example.com/${crypto.randomUUID()}/`.padEnd(2048, "a");
  await add(page, link);
  await expect(rows(page).first()).toContainText(link);
  await expectNoOverflow();
  await expectClearOfOpener();

  await rows(page).first().getByRole("link").click();
  await expect(heading(page)).toHaveText(link);
  await expectNoOverflow();
});
