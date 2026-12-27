import { createServer, type ServerResponse } from "node:http";
import type { AddressInfo } from "node:net";
import {
  afterAll,
  beforeAll,
  beforeEach,
  expect,
  onTestFinished,
  test,
  vi,
} from "vitest";
import { addKeyword, findTextProblem } from "@/lib/add-keyword";
import { isLink } from "@/lib/is-link";

const target = vi.hoisted(() => ({ baseUrl: "" }));

// The browser client has no base URL, so point it at the local server.
vi.mock("@/lib/api/browser", async () => {
  const { default: createClient } = await import("openapi-fetch");
  type Client = ReturnType<typeof createClient>;
  const post = (...args: Parameters<Client["POST"]>) =>
    createClient({ baseUrl: target.baseUrl }).POST(...args);
  return { api: { POST: post } };
});

// The backend: a local server that records each request and gives one answer.
let requests: { method?: string; url?: string; body: string }[] = [];
let answer: (response: ServerResponse) => void;

function reply(status: number, type: string, body: string) {
  return (response: ServerResponse) => {
    response.writeHead(status, { "content-type": type });
    response.end(body);
  };
}

const json = (status: number, body: unknown) =>
  reply(status, "application/json", JSON.stringify(body));

/** The backend's error body; "field" is left out when there is none. */
const failure = (status: number, code: string, field?: string) =>
  json(status, { error: { code, field } });

const backend = createServer((request, response) => {
  let body = "";
  request.setEncoding("utf8");
  request.on("data", (chunk: string) => (body += chunk));
  request.on("end", () => {
    requests.push({ method: request.method, url: request.url, body });
    answer(response);
  });
});

beforeAll(async () => {
  await new Promise<void>((resolve) => backend.listen(0, "127.0.0.1", resolve));
  const { port } = backend.address() as AddressInfo;
  target.baseUrl = `http://127.0.0.1:${port}`;
});

afterAll(() => {
  backend.close();
});

beforeEach(() => {
  requests = [];
  answer = json(201, { text: "Quang hợp" });
});

/** A link of exactly this many characters. */
const linkOf = (length: number) => "https://a.vn/".padEnd(length, "a");

test.each([
  ["nothing", "", "empty"],
  ["only spaces", " \u00a0 ", "empty"],
  ["300 characters outside the basic plane", "😀".repeat(300), null],
  ["300 characters after spaces", `  ${"a".repeat(300)}`, null],
  ["301 characters", "a".repeat(301), "too-long"],
  ["a link of 2,048 characters", linkOf(2048), null],
  ["a link of 2,049 characters", linkOf(2049), "link-too-long"],
  [
    "301 characters with a space after a link",
    "https://a.vn ".padEnd(301, "a"),
    "too-long",
  ],
])("finds the problem of %s", (_, text, problem) => {
  expect(findTextProblem(text)).toBe(problem);
});

test.each(["https://a.vn", "HTTP://a.vn"])("takes %s for a link", (text) => {
  expect(isLink(text)).toBe(true);
});

test.each([
  "a.vn",
  "ftp://a.vn",
  "https://",
  "https://a.vn ghi chú",
  "javascript:alert(1)//https://a.vn",
])("does not take %s for a link", (text) => {
  expect(isLink(text)).toBe(false);
});

test("sends the text as typed and gives the server's text", async () => {
  expect(await addKeyword("  Quang hợp ")).toStrictEqual({ text: "Quang hợp" });
  expect(requests).toHaveLength(1);
  const [{ method, url, body }] = requests;
  expect({ method, url }).toEqual({ method: "POST", url: "/api/keywords" });
  expect(JSON.parse(body)).toStrictEqual({ text: "  Quang hợp " });
});

test("sends nothing for an empty text", async () => {
  expect(await addKeyword("   ")).toStrictEqual({ problem: "empty" });
  expect(requests).toEqual([]);
});

test.each([
  ["a 401", failure(401, "UNAUTHENTICATED"), "signed-out"],
  ["a 422 INVALID_INPUT", failure(422, "INVALID_INPUT", "text"), "refused"],
  ["a 403", failure(403, "FORBIDDEN"), "not-saved"],
  ["a 500 in JSON", failure(500, "INTERNAL"), "not-saved"],
  [
    "a 500 in plain text",
    reply(500, "text/plain", "Internal Server Error"),
    "not-saved",
  ],
  [
    "a 200 with HTML",
    reply(200, "text/html", "<!doctype html><p>Sign in to Wi-Fi</p>"),
    "not-saved",
  ],
  [
    "a closed connection",
    (response: ServerResponse) => {
      response.socket?.destroy();
    },
    "not-saved",
  ],
])("tells what happened after %s", async (_, given, problem) => {
  answer = given;
  expect(await addKeyword("Quang hợp")).toStrictEqual({ problem });
  expect(requests).toHaveLength(1);
});

test("gives up on the backend after 10 seconds", async () => {
  const timeout = vi
    .spyOn(AbortSignal, "timeout")
    .mockReturnValue(AbortSignal.abort());
  onTestFinished(() => timeout.mockRestore());
  expect(await addKeyword("Quang hợp")).toStrictEqual({
    problem: "not-saved",
  });
  expect(timeout).toHaveBeenCalledWith(10_000);
});
