import { expect, fillSignIn, runBackend, signIn, test } from "./fixtures";

test("a server error is explained in Vietnamese and can be retried", async ({
  page,
  accountA,
}) => {
  await signIn(page, accountA);
  await runBackend("break-keywords");
  try {
    await page.goto("/library");
    await expect(page.getByText("Chưa tải được trang này.")).toBeVisible();
  } finally {
    await runBackend("restore-keywords");
  }
  await page.getByRole("button", { name: "Thử lại" }).click();
  await expect(page.getByRole("heading", { name: "Thư viện" })).toBeVisible();
});

test("a backend that is down is explained on the sign-in form and in the library", async ({
  page,
  context,
}) => {
  const frontend = "http://localhost:3101";
  const email = "learner@example.test";

  await page.goto(`${frontend}/sign-in`);
  await fillSignIn(page, email, "some-password");
  await expect(page.locator("p[role=alert]")).toHaveText(
    "Chưa đăng nhập được. Kiểm tra kết nối rồi thử lại.",
  );
  await expect(page.getByLabel("Email")).toHaveValue(email);

  await context.addCookies([
    { name: "session", value: "any-value", url: frontend },
  ]);
  await page.goto(`${frontend}/library`);
  await expect(page.getByText("Chưa tải được trang này.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Thử lại" })).toBeVisible();
});
