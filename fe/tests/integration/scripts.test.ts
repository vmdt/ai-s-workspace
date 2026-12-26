import { spawnSync } from "node:child_process";
import { beforeEach, expect, test } from "vitest";
import { createAccount } from "@/server/accounts";
import { db } from "@/server/db";
import { keyword, user } from "@/server/db/schema";
import { listKeywords } from "@/server/keywords";
import { resetDatabase } from "./helpers";

beforeEach(resetDatabase);

function run(script: string, args: string[] = [], env = {}) {
  const result = spawnSync(
    process.execPath,
    ["--import", "tsx", `scripts/${script}.ts`, ...args],
    { encoding: "utf8", env: { ...process.env, ...env } },
  );
  return { ...result, output: result.stdout + result.stderr };
}

/** A failed command explains itself in one line, without a stack trace. */
function expectFailure(result: ReturnType<typeof run>, reason: RegExp) {
  expect(result.status).toBe(1);
  expect(result.stderr.trim().split("\n")).toHaveLength(1);
  expect(result.stderr).toMatch(reason);
}

test("user-create adds the account and prints the password once", async () => {
  const result = run("user-create", ["--email", "an@example.test", "--name", "An"]);

  expect(result.status).toBe(0);
  expect(result.output.match(/\b[A-Za-z0-9]{20}\b/g)).toHaveLength(1);
  expect(await db.select().from(user)).toHaveLength(1);
});

test("user-create explains missing arguments and a used email", async () => {
  await createAccount({ email: "an@example.test", name: "An" });

  expectFailure(run("user-create", ["--name", "An"]), /--email/);
  expectFailure(
    run("user-create", ["--email", "an@example.test", "--name", "An"]),
    /already/,
  );
  expect(await db.select().from(user)).toHaveLength(1);
});

test("user-reset-password prints a new password, or fails for an unknown email", async () => {
  await createAccount({ email: "an@example.test", name: "An" });

  const reset = run("user-reset-password", ["--email", "an@example.test"]);
  expect(reset.status).toBe(0);
  expect(reset.output.match(/\b[A-Za-z0-9]{20}\b/g)).toHaveLength(1);

  expectFailure(run("user-reset-password", ["--email", "x@example.test"]), /No account/);
});

test("a command names the cause when the database is unreachable", () => {
  const result = run("user-reset-password", ["--email", "an@example.test"], {
    DATABASE_URL: "postgres://app:app@localhost:1/ai_study_test",
  });
  expectFailure(result, /^Database error: .*ECONNREFUSED/);
});

test("seed refuses a database on another machine", () => {
  const result = run("seed", [], {
    DATABASE_URL: "postgres://app:app@db.example.com:5432/ai_study",
  });
  expectFailure(result, /local/);
});

test("seed can run twice and leaves two accounts with keywords", async () => {
  expect(run("seed").status).toBe(0);
  expect(run("seed").status).toBe(0);

  const users = await db.select().from(user);
  expect(users.map((u) => u.email).sort()).toEqual([
    "an@example.test",
    "binh@example.test",
  ]);
  for (const { id } of users) expect(await listKeywords(id)).toHaveLength(4);
  expect(await db.select().from(keyword)).toHaveLength(8);
});
