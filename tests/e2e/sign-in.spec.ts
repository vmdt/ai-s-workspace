import { expect, fillSignIn, signIn, test } from "./fixtures";

const alert = "p[role=alert]";

test("signs in and opens the library", async ({ page, accountA }) => {
  await page.goto("/sign-in");
  await fillSignIn(page, accountA.email, accountA.password);
  await expect(page).toHaveURL("/library");
});

test("accepts an email with capitals and surrounding spaces", async ({
  page,
  accountA,
}) => {
  await page.goto("/sign-in");
  await fillSignIn(
    page,
    `  ${accountA.email.toUpperCase()} `,
    accountA.password,
  );
  await expect(page).toHaveURL("/library");
});

test("asks for empty fields without sending anything", async ({ page }) => {
  let requests = 0;
  await page.route("**/api/auth/sign-in/**", (route) => {
    requests++;
    return route.abort();
  });
  await page.goto("/sign-in");
  await page.getByRole("button", { name: "Đăng nhập" }).click();

  await expect(page.getByText("Nhập email.")).toBeVisible();
  await expect(page.getByText("Nhập mật khẩu.")).toBeVisible();
  await expect(page.getByLabel("Email")).toBeFocused();
  expect(requests).toBe(0);
});

test("points out a malformed email", async ({ page }) => {
  await page.goto("/sign-in");
  await fillSignIn(page, "abc", "some-password");
  await expect(page.getByText("Email chưa đúng định dạng.")).toBeVisible();
});

test("explains a wrong password and keeps the email", async ({
  page,
  accountA,
}) => {
  await page.goto("/sign-in");
  await fillSignIn(page, accountA.email, "wrong-password");
  await expect(page.locator(alert)).toHaveText(
    "Email hoặc mật khẩu không đúng.",
  );
  await expect(page.getByLabel("Email")).toHaveValue(accountA.email);
});

test("stops the 6th attempt in a minute", async ({ page, accountB }) => {
  await page.goto("/sign-in");
  for (let attempt = 1; attempt <= 6; attempt++) {
    const answered = page.waitForResponse("**/api/auth/sign-in/email");
    await fillSignIn(page, accountB.email, "wrong-password");
    await answered;
  }
  await expect(page.locator(alert)).toHaveText(
    "Bạn đã thử quá nhiều lần. Hãy đợi một phút rồi thử lại.",
  );
});

test("explains a lost connection and lets the user retry", async ({
  page,
  accountA,
}) => {
  await page.route("**/api/auth/sign-in/email", (route) => route.abort());
  await page.goto("/sign-in");
  await fillSignIn(page, accountA.email, accountA.password);
  await expect(page.locator(alert)).toHaveText(
    "Chưa đăng nhập được. Kiểm tra kết nối rồi thử lại.",
  );

  await page.unroute("**/api/auth/sign-in/email");
  await page.getByRole("button", { name: "Đăng nhập" }).click();
  await expect(page).toHaveURL("/library");
});

test("locks the button while sending", async ({ page, accountA }) => {
  let release = () => {};
  const held = new Promise<void>((resolve) => (release = resolve));
  await page.route("**/api/auth/sign-in/email", async (route) => {
    await held;
    await route.continue();
  });
  await page.goto("/sign-in");
  await fillSignIn(page, accountA.email, accountA.password);
  await expect(
    page.getByRole("button", { name: "Đang đăng nhập…" }),
  ).toBeDisabled();
  release();
  await expect(page).toHaveURL("/library");
});

test.describe("before JavaScript has loaded", () => {
  test.use({ javaScriptEnabled: false });

  test("the form cannot put the password in the address", async ({ page }) => {
    await page.goto("/sign-in");
    await expect(page.getByRole("button", { name: "Đăng nhập" })).toBeDisabled();
    await expect(page.locator("form")).toHaveAttribute("method", "post");
  });
});

test("sends a signed-in user straight on", async ({ page, accountA }) => {
  await signIn(page, accountA);
  await page.goto("/sign-in");
  await expect(page).toHaveURL("/library");
});

test("never leaves the site after sign-in", async ({ page, accountA }) => {
  await page.goto("/sign-in?next=https://evil.com");
  await fillSignIn(page, accountA.email, accountA.password);
  await expect(page).toHaveURL("/library");
});

test("asks a signed-out visitor to sign in", async ({ page }) => {
  await page.goto("/library");
  await expect(page).toHaveURL("/sign-in?next=%2Flibrary");
  await expect(
    page.getByText("Bạn cần đăng nhập để mở keyword này."),
  ).toBeHidden();
});

test("points to the administrator instead of self-service", async ({
  page,
}) => {
  await page.goto("/sign-in");
  await expect(
    page.getByText("Quên mật khẩu? Hãy liên hệ người quản trị."),
  ).toBeVisible();
  await expect(page.getByText("Tạo tài khoản")).toBeHidden();
});
