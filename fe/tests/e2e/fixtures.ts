import { execFile } from "node:child_process";
import { randomInt } from "node:crypto";
import path from "node:path";
import { promisify } from "node:util";
import { test as base, expect, type Page } from "@playwright/test";
import { backendEnv } from "./environment";

export { expect };

export type TestAccount = {
  email: string;
  password: string;
  /** Newest first, as the library lists them. */
  keywords: { id: string; text: string }[];
};

const execute = promisify(execFile);
const backendDirectory = path.resolve(__dirname, "../../../be");

/** Runs a data command of the backend; be/tests/support/e2e.py lists them. */
export async function runBackend<T>(...args: string[]): Promise<T> {
  try {
    const { stdout } = await execute(
      "uv",
      ["run", "python", "-m", "tests.support.e2e", ...args],
      { cwd: backendDirectory, env: { ...process.env, ...backendEnv } },
    );
    return JSON.parse(stdout) as T;
  } catch (error) {
    const { stderr, message } = error as Error & { stderr?: string };
    throw new Error(`${args[0]} failed: ${stderr || message}`);
  }
}

/** The keywords are dated 20 January 2026 and earlier, a day apart. */
export function makeAccount(texts: string[]): Promise<TestAccount> {
  const keywords = texts.map((text) => `--keyword=${text}`);
  return runBackend("create-user", ...keywords);
}

type WorkerFixtures = {
  accountA: TestAccount;
  accountB: TestAccount;
  accountEmpty: TestAccount;
  /** For tests that add keywords; no test compares its whole list. */
  accountWriter: TestAccount;
  /** For categories and tags, so that no other test's lists change. */
  accountOrganizer: TestAccount;
  /** For enrichment: its keywords are added during the tests, so they get runs. */
  accountResearcher: TestAccount;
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
  accountWriter: [
    async ({}, provide) => {
      await provide(await makeAccount(["Có sẵn"]));
    },
    { scope: "worker" },
  ],
  accountOrganizer: [
    async ({}, provide) => {
      await provide(
        await makeAccount([
          "Chủ nghĩa khắc kỷ",
          "Định lý Bayes",
          "Lạm phát",
          "Hiệu ứng nhà kính",
          "Trí nhớ làm việc",
          "Quy luật cung cầu",
        ]),
      );
    },
    { scope: "worker" },
  ],
  accountResearcher: [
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

/**
 * Runs `open`, which must load a signed-in page, and clears the cookies only
 * after that page's session renewal is answered. An answer that arrives later
 * would set the session cookie again.
 */
export async function clearCookiesAfterRenewal(
  page: Page,
  open: () => Promise<unknown>,
): Promise<void> {
  // Waits for a request sent from now on, so an earlier page's does not count.
  const renewal = page.waitForRequest("**/api/auth/renew");
  await open();
  await (await renewal).response();
  await page.context().clearCookies();
}

/** Makes the account's sessions look last renewed this many days ago. */
export async function ageSession(email: string, days: number): Promise<void> {
  await runBackend("age-session", `--email=${email}`, `--days=${days}`);
}
