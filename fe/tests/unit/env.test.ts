import { expect, test } from "vitest";
import { parseEnv } from "@/server/env";

const valid = {
  DATABASE_URL: "postgres://app:app@localhost:5433/ai_study",
  BETTER_AUTH_SECRET: "x".repeat(32),
  BETTER_AUTH_URL: "http://localhost:3000",
};

test("returns valid configuration", () => {
  expect(parseEnv({ ...valid, UNRELATED: "1" })).toEqual(valid);
});

test.each(Object.keys(valid))("names %s when it is missing", (name) => {
  expect(() => parseEnv({ ...valid, [name]: undefined })).toThrow(name);
});

test.each(Object.keys(valid))("names %s when it is empty", (name) => {
  expect(() => parseEnv({ ...valid, [name]: "" })).toThrow(name);
});

test("rejects a secret under 32 characters without showing it", () => {
  const parse = () => parseEnv({ ...valid, BETTER_AUTH_SECRET: "short-value" });
  expect(parse).toThrow("BETTER_AUTH_SECRET");
  expect(parse).not.toThrow("short-value");
});
