import { afterEach, expect, test, vi } from "vitest";
import { apiUrl, parseEnv } from "@/lib/env";

const password = "s3cret-passw0rd";

afterEach(() => {
  vi.unstubAllEnvs();
});

test.each([
  ["http://localhost", "http://localhost"],
  ["https://api.example.test", "https://api.example.test"],
  ["http://127.0.0.1:8000", "http://127.0.0.1:8000"],
  ["http://localhost:8000/", "http://localhost:8000"],
])("takes the origin of %s", (value, origin) => {
  expect(parseEnv({ API_URL: value, UNRELATED: "1" })).toEqual({
    API_URL: origin,
  });
});

test.each([
  ["a missing value", undefined],
  ["an empty value", ""],
  ["a value that is not an address", "backend"],
  ["another protocol", "ftp://localhost"],
  ["a path", "http://localhost:8000/api"],
  ["a query", "http://localhost:8000/?a=1"],
  ["a hash", "http://localhost:8000/#a"],
  ["a user name", "http://user@localhost:8000"],
  ["a password", `http://user:${password}@localhost:8000`],
])("names API_URL for %s", (_, value) => {
  expect(() => parseEnv({ API_URL: value })).toThrow("API_URL");
});

test.each([
  `http://user:${password}@localhost:8000`,
  `ftp://user:${password}@localhost`,
  `${password} is not an address`,
])("does not show the rejected value %#", (value) => {
  const parse = () => parseEnv({ API_URL: value });
  expect(parse).toThrow("API_URL");
  expect(parse).not.toThrow(password);
});

test("reads the address when called, not when imported", () => {
  vi.stubEnv("API_URL", "http://localhost:8001");
  expect(apiUrl()).toBe("http://localhost:8001");

  vi.stubEnv("API_URL", "http://localhost:8002/");
  expect(apiUrl()).toBe("http://localhost:8002");
});
