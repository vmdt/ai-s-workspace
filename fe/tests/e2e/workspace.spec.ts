import {
  ageSession,
  expect,
  fillSignIn,
  htmlKeyword,
  longKeyword,
  signIn,
  test,
} from "./fixtures";

const notFoundText =
  "Không tìm thấy keyword này. Có thể link sai hoặc keyword đã bị xóa.";

test("AC1: the library shows only the user's keywords, newest first", async ({
  page,
  accountA,
}) => {
  await signIn(page, accountA);
  const items = page.getByRole("main").getByRole("listitem");
  await expect(items.getByRole("link")).toHaveText([
    "Spaced repetition",
    "Quang hợp",
    htmlKeyword,
    longKeyword,
  ]);
  await expect(items.first()).toContainText("20 thg 1, 2026");
});

test("AC2: a keyword link survives signing in", async ({ page, accountA }) => {
  const { id, text } = accountA.keywords[0];
  await page.goto(`/keywords/${id}`);
  await expect(page).toHaveURL(`/sign-in?next=%2Fkeywords%2F${id}`);
  await expect(
    page.getByText("Bạn cần đăng nhập để mở keyword này."),
  ).toBeVisible();

  await fillSignIn(page, accountA.email, accountA.password);
  await expect(page).toHaveURL(`/keywords/${id}`);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(text);
  await expect(page.getByText("20 thg 1, 2026")).toBeVisible();
});

test("AC3: someone else's keyword looks like a missing one", async ({
  page,
  accountA,
  accountB,
}) => {
  await signIn(page, accountA);
  const bodies: string[] = [];
  for (const id of [accountB.keywords[0].id, crypto.randomUUID(), "abc"]) {
    const response = await page.goto(`/keywords/${id}`);
    expect(response?.status()).toBe(404);
    await expect(page.getByText(notFoundText)).toBeVisible();
    await expect(page.getByRole("link", { name: "Về thư viện" })).toHaveAttribute(
      "href",
      "/library",
    );
    bodies.push(await page.locator("body").innerText());
  }
  expect(new Set(bodies).size).toBe(1);
  expect(bodies[0]).not.toContain(accountB.keywords[0].text);
});

test("an empty library says so", async ({ page, accountEmpty }) => {
  await signIn(page, accountEmpty);
  await expect(page.getByText("Thư viện của bạn đang trống.")).toBeVisible();
});

test("HTML stays text and long words fit a phone", async ({
  page,
  accountA,
}) => {
  await page.setViewportSize({ width: 375, height: 700 });
  await signIn(page, accountA);
  const overflow = () =>
    page.evaluate(
      () => document.documentElement.scrollWidth - window.innerWidth,
    );
  await expect(page.getByRole("link", { name: htmlKeyword })).toBeVisible();
  expect(await overflow()).toBeLessThanOrEqual(0);

  await page.getByRole("link", { name: longKeyword }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText(longKeyword);
  expect(await overflow()).toBeLessThanOrEqual(0);
});

test("signing out ends the session on the server", async ({
  page,
  request,
  accountA,
}) => {
  await signIn(page, accountA);
  const cookie = (await page.context().cookies())
    .map(({ name, value }) => `${name}=${value}`)
    .join("; ");
  const openWithOldCookie = () =>
    request.get("/library", { headers: { cookie }, maxRedirects: 0 });
  expect((await openWithOldCookie()).status()).toBe(200);

  await page.getByRole("button", { name: "Đăng xuất" }).click();
  await expect(page).toHaveURL("/sign-in");
  await page.goto("/library");
  await expect(page).toHaveURL("/sign-in?next=%2Flibrary");
  expect((await openWithOldCookie()).status()).toBe(307);
});

test("a failed sign-out is reported", async ({ page, accountA }) => {
  await signIn(page, accountA);
  await page.route("**/api/auth/sign-out", (route) => route.abort());
  await page.getByRole("button", { name: "Đăng xuất" }).click();
  await expect(page.getByText("Chưa đăng xuất được. Hãy thử lại.")).toBeVisible();
  await expect(page).toHaveURL("/library");
});

test("a daily visitor gets a renewed cookie, not only a renewed session", async ({
  page,
  accountEmpty,
}) => {
  const isRenewal = "**/api/auth/get-session";
  const firstVisit = page.waitForResponse(isRenewal);
  await signIn(page, accountEmpty);
  await firstVisit;

  await ageSession(accountEmpty.email, 2);
  const nextVisit = page.waitForResponse(isRenewal);
  await page.goto("/library");
  const cookies = await (await nextVisit).headerValue("set-cookie");
  expect(cookies).toContain("session_token=");
});

test("works with the keyboard alone", async ({ page, accountA }) => {
  await page.goto("/sign-in");
  await expect(page.getByRole("button", { name: "Đăng nhập" })).toBeEnabled();
  await page.keyboard.press("Tab");
  await page.keyboard.type(accountA.email);
  await page.keyboard.press("Tab");
  await page.keyboard.type(accountA.password);
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL("/library");

  const link = page.getByRole("link", { name: accountA.keywords[0].text });
  await expect(link).toBeVisible();
  for (let i = 0; i < 6; i++) {
    if (await link.evaluate((el) => el === document.activeElement)) break;
    await page.keyboard.press("Tab");
  }
  await expect(link).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(`/keywords/${accountA.keywords[0].id}`);
});

test("the home page opens the library, unknown pages are not found", async ({
  page,
  accountA,
}) => {
  await signIn(page, accountA);
  await page.goto("/");
  await expect(page).toHaveURL("/library");

  const response = await page.goto("/khong-co");
  expect(response?.status()).toBe(404);
  await expect(page.getByText("Không tìm thấy trang này.")).toBeVisible();
});
