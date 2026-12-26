import { expect, test } from "vitest";
import { safeReturnPath, signInPath } from "@/lib/return-path";

test.each(["/library", "/keywords/abc", "/library?q=a#b", "/sign-in-help"])(
  "keeps %s",
  (path) => {
    expect(safeReturnPath(path)).toBe(path);
  },
);

test.each([
  "https://evil.com",
  "//evil.com",
  "/\\evil.com",
  "/..//evil.com",
  "/\t/evil.com",
  "javascript:alert(1)",
  "library",
  "",
  undefined,
  ["/library", "/x"],
  "/sign-in",
  "/sign-in/",
  "/sign-in?next=/library",
  "/x/../sign-in",
  "/api/auth/sign-out",
])("replaces %j with /library", (value) => {
  expect(safeReturnPath(value)).toBe("/library");
});

test("encodes the return path", () => {
  expect(signInPath("/keywords/abc")).toBe("/sign-in?next=%2Fkeywords%2Fabc");
});
