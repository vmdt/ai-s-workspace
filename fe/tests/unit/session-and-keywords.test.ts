import { createServer, type IncomingHttpHeaders } from "node:http";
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
import { getKeyword, listKeywords, listProgress } from "@/lib/keywords";
import { listCategories, listTags } from "@/lib/labels";
import { getCurrentUser } from "@/lib/session";

/** The cookies of the visitor, already decoded, as cookies() gives them. */
const visitor = vi.hoisted(() => new Map<string, string>());

vi.mock("next/headers", () => {
  const all = () => Array.from(visitor, ([name, value]) => ({ name, value }));
  const header = () =>
    all()
      .map(({ name, value }) => `${name}=${value}`)
      .join("; ");
  return {
    cookies: async () => ({
      get: (name: string) => all().find((cookie) => cookie.name === name),
      getAll: all,
      toString: header,
    }),
    headers: async () => new Headers({ cookie: header() }),
  };
});
vi.mock("next/navigation", () => ({ redirect: vi.fn() }));

// The backend: a local server that records each request and gives one answer.
let requests: { url: string; headers: IncomingHttpHeaders }[] = [];
let answer: { status: number; body: unknown };

const backend = createServer((request, response) => {
  requests.push({ url: request.url ?? "", headers: request.headers });
  response.writeHead(answer.status, { "content-type": "application/json" });
  response.end(JSON.stringify(answer.body));
});

const user = { id: "u1", name: "Lan", email: "lan@example.test" };
const keyword = {
  id: "k1",
  text: "Quang hợp",
  created_at: "2026-01-20T05:00:00Z",
  study_status: "new",
  enrichment: null,
};

beforeAll(async () => {
  await new Promise<void>((resolve) => backend.listen(0, "127.0.0.1", resolve));
  const { port } = backend.address() as AddressInfo;
  vi.stubEnv("API_URL", `http://127.0.0.1:${port}`);
});

afterAll(() => {
  vi.unstubAllEnvs();
  backend.close();
});

beforeEach(() => {
  requests = [];
  answer = { status: 200, body: user };
  visitor.clear();
  visitor.set("session", "token-123");
});

test("has no user without a cookie, and does not ask the backend", async () => {
  visitor.clear();
  expect(await getCurrentUser()).toBeNull();
  expect(requests).toEqual([]);
});

test("gives the user of the session", async () => {
  expect(await getCurrentUser()).toEqual(user);
  expect(requests.map(({ url }) => url)).toEqual(["/api/auth/me"]);
});

test("has no user when the session is refused", async () => {
  answer = { status: 401, body: {} };
  expect(await getCurrentUser()).toBeNull();
});

test("throws on a server error without the body or the cookie", async () => {
  answer = { status: 500, body: { detail: "private-body-text" } };
  const error: unknown = await getCurrentUser().catch((thrown) => thrown);
  expect(error).toBeInstanceOf(Error);
  const { message } = error as Error;
  expect(message).toContain("500");
  expect(message).not.toContain("private-body-text");
  expect(message).not.toContain("token-123");
});

test("gives up on the backend after 10 seconds", async () => {
  const timeout = vi
    .spyOn(AbortSignal, "timeout")
    .mockReturnValue(AbortSignal.abort());
  onTestFinished(() => timeout.mockRestore());
  await expect(getCurrentUser()).rejects.toThrow();
  expect(timeout).toHaveBeenCalledWith(10_000);
});

test("gives no keyword for a 404", async () => {
  answer = { status: 404, body: {} };
  expect(await getKeyword("k1")).toBeNull();
});

test("throws, not 'not found', when a keyword request is refused", async () => {
  answer = { status: 401, body: {} };
  await expect(getKeyword("k1")).rejects.toThrow("401");
});

const expectedKeyword = {
  id: "k1",
  text: "Quang hợp",
  createdAt: new Date(Date.UTC(2026, 0, 20, 5)),
  studyStatus: "new",
  enrichment: null,
};

test("turns created_at into a Date, and the list has no labels", async () => {
  answer = { status: 200, body: { items: [keyword] } };
  expect(await listKeywords()).toStrictEqual([expectedKeyword]);
});

test("gives a keyword's category and its tags in Vietnamese order", async () => {
  const category = { id: "c1", name: "Sinh học" };
  // By code point these would be "Dân số", "Ăn uống", "Đạo đức".
  const food = { id: "t1", name: "Ăn uống" };
  const population = { id: "t2", name: "Dân số" };
  const ethics = { id: "t3", name: "Đạo đức" };
  answer = {
    status: 200,
    body: {
      ...keyword,
      category,
      tags: [ethics, population, food],
      summary: null,
    },
  };

  expect(await getKeyword("k1")).toStrictEqual({
    ...expectedKeyword,
    category,
    tags: [food, population, ethics],
    summary: null,
  });
});

test("gives a keyword without a category or tags", async () => {
  answer = {
    status: 200,
    body: { ...keyword, category: null, tags: [], summary: null },
  };
  expect(await getKeyword("k1")).toStrictEqual({
    ...expectedKeyword,
    category: null,
    tags: [],
    summary: null,
  });
});

const succeeded = { state: "succeeded", step: null, error_code: null };
const failed = { state: "failed", step: null, error_code: "NO_SOURCES" };
const writing = { state: "processing", step: "writing", error_code: null };

test("passes on the run of each listed keyword", async () => {
  answer = {
    status: 200,
    body: {
      items: [
        { ...keyword, enrichment: writing },
        { ...keyword, id: "k2", enrichment: null },
      ],
    },
  };
  expect(await listKeywords()).toStrictEqual([
    { ...expectedKeyword, enrichment: writing },
    { ...expectedKeyword, id: "k2" },
  ]);
});

test("passes on a keyword's run and summary", async () => {
  const summary = {
    definition: "Cây tạo chất hữu cơ từ ánh sáng.",
    sources: [
      { title: "Trang hai", url: "https://two.example.test/" },
      { title: "Trang một", url: "https://one.example.test/" },
    ],
  };
  answer = {
    status: 200,
    body: {
      ...keyword,
      category: null,
      tags: [],
      enrichment: succeeded,
      summary,
    },
  };
  expect(await getKeyword("k1")).toStrictEqual({
    ...expectedKeyword,
    enrichment: succeeded,
    category: null,
    tags: [],
    summary,
  });
});

test("gives the progress in the backend's order, with the session", async () => {
  answer = {
    status: 200,
    body: {
      items: [
        { keyword_id: "k2", keyword_text: "Zeta", ...writing },
        { keyword_id: "k1", keyword_text: "Alpha", ...failed },
      ],
    },
  };
  expect(await listProgress()).toStrictEqual([
    { keywordId: "k2", keywordText: "Zeta", enrichment: writing },
    { keywordId: "k1", keywordText: "Alpha", enrichment: failed },
  ]);
  expect(requests.map(({ url }) => url)).toEqual(["/api/enrichment-status"]);
  expect(requests[0].headers.cookie).toBe("session=token-123");
});

test.each([401, 500])(
  "throws when the progress request gets a %i",
  async (status) => {
    answer = { status, body: {} };
    await expect(listProgress()).rejects.toThrow(String(status));
  },
);

// Neither as sent nor by code point are these in Vietnamese order.
const unsortedLabels = [
  { id: "l3", name: "Đạo đức", keyword_count: 3 },
  { id: "l2", name: "Dân số", keyword_count: 0 },
  { id: "l1", name: "Ăn uống", keyword_count: 1 },
];
const sortedLabels = [
  { id: "l1", name: "Ăn uống", keywordCount: 1 },
  { id: "l2", name: "Dân số", keywordCount: 0 },
  { id: "l3", name: "Đạo đức", keywordCount: 3 },
];

test("gives the categories in Vietnamese order, with the counts", async () => {
  answer = {
    status: 200,
    body: { items: unsortedLabels, uncategorized_count: 7 },
  };
  expect(await listCategories()).toStrictEqual({
    items: sortedLabels,
    uncategorizedCount: 7,
  });
  expect(requests.map(({ url }) => url)).toEqual(["/api/categories"]);
});

test("gives the tags in Vietnamese order, with the counts", async () => {
  answer = { status: 200, body: { items: unsortedLabels } };
  expect(await listTags()).toStrictEqual(sortedLabels);
  expect(requests.map(({ url }) => url)).toEqual(["/api/tags"]);
});

test("passes on the session cookie and no other", async () => {
  visitor.set("tracking", "abc");
  visitor.set("theme", "dark");
  await getCurrentUser();
  expect(requests[0].headers.cookie).toBe("session=token-123");
});

test.each([
  ["a second cookie", "abc; other=1"],
  ["a line break", "abc\r\nx-injected: 1"],
  ["a letter outside ASCII", "abcé"],
])("keeps one cookie when the value holds %s", async (_, value) => {
  visitor.set("session", value);
  await expect(getCurrentUser()).resolves.toEqual(user);
  expect(requests[0].headers.cookie).toMatch(/^session=[^;\s]+$/);
  expect(requests[0].headers).not.toHaveProperty("x-injected");
});

test("keeps an ID with /, ? and .. inside /api/keywords/", async () => {
  answer = { status: 404, body: {} };
  const id = "../auth/me?x=1";
  expect(await getKeyword(id)).toBeNull();

  const [{ url }] = requests;
  expect(url).toMatch(/^\/api\/keywords\/[^/?]+$/);
  expect(decodeURIComponent(url.slice("/api/keywords/".length))).toBe(id);
});
