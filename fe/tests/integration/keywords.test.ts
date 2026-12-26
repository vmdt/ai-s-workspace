import { beforeEach, expect, test } from "vitest";
import { db } from "@/server/db";
import { keyword } from "@/server/db/schema";
import { getKeyword, listKeywords } from "@/server/keywords";
import { insertUser, resetDatabase } from "./helpers";

let a: string;
let b: string;
let idOfA: string;
let idOfB: string;

async function insertKeyword(userId: string, text: string, createdAt: string) {
  const [row] = await db
    .insert(keyword)
    .values({ userId, text, createdAt: new Date(createdAt) })
    .returning();
  return row.id;
}

beforeEach(async () => {
  await resetDatabase();
  a = await insertUser("a@example.test");
  b = await insertUser("b@example.test");
  idOfA = await insertKeyword(a, "mới", "2026-01-02T00:00:00Z");
  await insertKeyword(a, "cũ", "2026-01-01T00:00:00Z");
  idOfB = await insertKeyword(b, "của B", "2026-01-03T00:00:00Z");
});

test("lists only the user's keywords, newest first", async () => {
  expect((await listKeywords(a)).map((k) => k.text)).toEqual(["mới", "cũ"]);
});

test("returns the user's own keyword", async () => {
  expect(await getKeyword(a, idOfA)).toEqual({
    id: idOfA,
    text: "mới",
    createdAt: new Date("2026-01-02T00:00:00Z"),
  });
});

test("returns null for another account's keyword", async () => {
  expect(await getKeyword(a, idOfB)).toBeNull();
});

test("returns null for an unknown ID", async () => {
  expect(await getKeyword(a, crypto.randomUUID())).toBeNull();
});

test.each(["abc", "", "1' OR '1'='1"])(
  "returns null for malformed ID %j",
  async (id) => {
    expect(await getKeyword(a, id)).toBeNull();
  },
);

test("the database rejects a keyword of only whitespace", async () => {
  await expect(
    db.insert(keyword).values({ userId: a, text: " \n " }),
  ).rejects.toThrow();
  expect(await listKeywords(a)).toHaveLength(2);
});
