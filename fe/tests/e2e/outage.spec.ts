import { sql } from "drizzle-orm";
import { db } from "@/server/db";
import { expect, signIn, test } from "./fixtures";

test("a server error is explained in Vietnamese and can be retried", async ({
  page,
  accountA,
}) => {
  await signIn(page, accountA);
  await db.execute(sql`alter table keyword rename to keyword_offline`);
  try {
    await page.goto("/library");
    await expect(page.getByText("Chưa tải được trang này.")).toBeVisible();
  } finally {
    await db.execute(sql`alter table keyword_offline rename to keyword`);
  }
  await page.getByRole("button", { name: "Thử lại" }).click();
  await expect(page.getByRole("heading", { name: "Thư viện" })).toBeVisible();
});
