import { randomInt, randomUUID } from "node:crypto";
import { test as base, expect, type Page } from "@playwright/test";
import { eq } from "drizzle-orm";
import { createAccount } from "@/server/accounts";
import { db } from "@/server/db";
import { keyword, session, user } from "@/server/db/schema";

export { expect };

export type TestAccount = {
  email: string;
  password: string;
  /** Newest first, as the library lists them. */
  keywords: { id: string; text: string }[];
};

async function makeAccount(texts: string[]): Promise<TestAccount> {
  const email = `${randomUUID()}@example.test`;
  const { userId, password } = await createAccount({ email, name: "Test" });
  const keywords = texts.map((text, index) => ({
    id: randomUUID(),
    userId,
    text,
    createdAt: new Date(Date.UTC(2026, 0, 20 - index, 5)),
  }));
  if (keywords.length) await db.insert(keyword).values(keywords);
  return { email, password, keywords };
}

type WorkerFixtures = {
  accountA: TestAccount;
  accountB: TestAccount;
  accountEmpty: TestAccount;
};

export const htmlKeyword = "<b>đậm</b>";
export const longKeyword = "x".repeat(300);

export const test = base.extend<object, WorkerFixtures>({
  // A new address per test, so tests do not use up each other's 5 attempts.
  extraHTTPHeaders: async ({}, provide) => {
    const ip = `198.${randomInt(18, 20)}.${randomInt(256)}.${randomInt(1, 255)}`;
    await provide({ "x-real-ip": ip });
  },
  accountA: [
    async ({}, provide) => {
      await provide(
        await makeAccount([
          "Spaced repetition",
          "Quang hợp",
          htmlKeyword,
          longKeyword,
        ]),
      );
    },
    { scope: "worker" },
  ],
  accountB: [
    async ({}, provide) => {
      await provide(await makeAccount(["Của riêng B"]));
    },
    { scope: "worker" },
  ],
  accountEmpty: [
    async ({}, provide) => {
      await provide(await makeAccount([]));
    },
    { scope: "worker" },
  ],
});

export async function fillSignIn(
  page: Page,
  email: string,
  password: string,
): Promise<void> {
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Mật khẩu", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Đăng nhập" }).click();
}

export async function signIn(page: Page, account: TestAccount): Promise<void> {
  await page.goto("/sign-in");
  await fillSignIn(page, account.email, account.password);
  await page.waitForURL("**/library");
}

/** Makes the account's sessions look last renewed this many days ago. */
export async function ageSession(email: string, days: number): Promise<void> {
  const [{ id }] = await db.select().from(user).where(eq(user.email, email));
  const expiresAt = new Date(Date.now() + (7 - days) * 24 * 60 * 60 * 1000);
  await db.update(session).set({ expiresAt }).where(eq(session.userId, id));
}
