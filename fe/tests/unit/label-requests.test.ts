import { createServer, type ServerResponse } from "node:http";
import type { AddressInfo } from "node:net";
import {
  afterAll,
  beforeAll,
  beforeEach,
  describe,
  expect,
  onTestFinished,
  test,
  vi,
} from "vitest";
import {
  addTag,
  createLabel,
  deleteLabel,
  findNameProblem,
  type LabelKind,
  labelMessage,
  type LabelProblem,
  removeTag,
  renameLabel,
  setCategory,
} from "@/lib/label-requests";

const target = vi.hoisted(() => ({ baseUrl: "" }));

// The browser client has no base URL, so point it at the local server.
vi.mock("@/lib/api/browser", async () => {
  const { default: createClient } = await import("openapi-fetch");
  type Client = ReturnType<typeof createClient>;
  const client = () => createClient({ baseUrl: target.baseUrl });
  return {
    api: {
      POST: (...args: Parameters<Client["POST"]>) => client().POST(...args),
      PUT: (...args: Parameters<Client["PUT"]>) => client().PUT(...args),
      PATCH: (...args: Parameters<Client["PATCH"]>) => client().PATCH(...args),
      DELETE: (...args: Parameters<Client["DELETE"]>) =>
        client().DELETE(...args),
    },
  };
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

const label = { id: "c1", name: "Triết học", keyword_count: 0 };

/** The backend's answer to a change that worked. */
const saved = (status: number) =>
  status === 204 ? reply(204, "text/plain", "") : json(status, label);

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
  answer = saved(201);
});

type Change = {
  title: string;
  run: () => Promise<LabelProblem | null>;
  success: 200 | 201 | 204;
  method: string;
  url: string;
  body: unknown;
};

const change = (
  title: string,
  run: Change["run"],
  success: Change["success"],
  method: string,
  url: string,
  body: unknown = null,
): Change => ({ title, run, success, method, url, body });

const name = "Triết học";

const changes: Change[] = [
  change(
    "createLabel of a category",
    () => createLabel("category", name),
    201,
    "POST",
    "/api/categories",
    { name },
  ),
  change(
    "createLabel of a tag",
    () => createLabel("tag", name),
    201,
    "POST",
    "/api/tags",
    { name },
  ),
  change(
    "renameLabel of a category",
    () => renameLabel("category", "c1", name),
    200,
    "PATCH",
    "/api/categories/c1",
    { name },
  ),
  change(
    "renameLabel of a tag",
    () => renameLabel("tag", "t1", name),
    200,
    "PATCH",
    "/api/tags/t1",
    { name },
  ),
  change(
    "deleteLabel of a category",
    () => deleteLabel("category", "c1"),
    204,
    "DELETE",
    "/api/categories/c1",
  ),
  change(
    "deleteLabel of a tag",
    () => deleteLabel("tag", "t1"),
    204,
    "DELETE",
    "/api/tags/t1",
  ),
  change(
    "setCategory",
    () => setCategory("k1", "c1"),
    204,
    "PUT",
    "/api/keywords/k1/category",
    { category_id: "c1" },
  ),
  change(
    "addTag",
    () => addTag("k1", "t1"),
    204,
    "PUT",
    "/api/keywords/k1/tags/t1",
  ),
  change(
    "removeTag",
    () => removeTag("k1", "t1"),
    204,
    "DELETE",
    "/api/keywords/k1/tags/t1",
  ),
];

describe.each(changes)("$title", ({ run, success, method, url, body }) => {
  test(`is saved by a ${success}`, async () => {
    answer = saved(success);
    expect(await run()).toBeNull();
    expect(
      requests.map((request) => ({
        method: request.method,
        url: request.url,
        body: request.body ? JSON.parse(request.body) : null,
      })),
    ).toEqual([{ method, url, body }]);
  });

  test.each([
    [401, "signed-out"],
    [404, "gone"],
    [409, "duplicate"],
    [422, "refused"],
    [500, "not-saved"],
  ])("reads a %i as %s", async (status, problem) => {
    answer = json(status, { error: { code: "ANY" } });
    expect(await run()).toBe(problem);
  });

  test("is not saved by a 200 with a page of HTML", async () => {
    answer = reply(200, "text/html", "<!doctype html><title>Wi-Fi</title>");
    expect(await run()).toBe("not-saved");
  });

  test("is not saved when the connection closes", async () => {
    answer = (response) => response.destroy();
    expect(await run()).toBe("not-saved");
  });

  test("gives up on a silent backend after 10 seconds", async () => {
    // The real signal, only much sooner.
    const soon = AbortSignal.timeout(100);
    const timeout = vi.spyOn(AbortSignal, "timeout").mockReturnValue(soon);
    onTestFinished(() => timeout.mockRestore());
    answer = () => {};

    expect(await run()).toBe("not-saved");

    expect(timeout).toHaveBeenCalledWith(10_000);
    expect(requests).toHaveLength(1);
  });
});

test.each(changes.filter(({ method }) => method === "POST" || method === "DELETE"))(
  "$title is not saved by a 200",
  async ({ run }) => {
    answer = json(200, label);
    expect(await run()).toBe("not-saved");
  },
);

test("setCategory sends null to take the category away", async () => {
  answer = saved(204);
  expect(await setCategory("k1", null)).toBeNull();
  expect(JSON.parse(requests[0].body)).toEqual({ category_id: null });
});

const creates = (kind: LabelKind, value: string) => createLabel(kind, value);
const renames = (kind: LabelKind, value: string) =>
  renameLabel(kind, "x1", value);

describe.each([
  ["createLabel", creates, 201],
  ["renameLabel", renames, 200],
] as const)("the name given to %s", (_, run, success) => {
  describe.each(["category", "tag"] as const)("of a %s", (kind) => {
    beforeEach(() => {
      answer = saved(success);
    });

    test.each([
      ["nothing", ""],
      ["only spaces", " \u00a0\t "],
    ])("is empty as %s, and nothing is sent", async (_, value) => {
      expect(await run(kind, value)).toBe("empty");
      expect(requests).toEqual([]);
    });

    test("may have 50 characters outside the basic plane", async () => {
      const value = "😀".repeat(50);
      expect(await run(kind, `  ${value}  `)).toBeNull();
      expect(JSON.parse(requests[0].body)).toEqual({ name: value });
    });

    test("may not have 51, and nothing is sent", async () => {
      expect(await run(kind, "😀".repeat(51))).toBe("too-long");
      expect(requests).toEqual([]);
    });
  });

  const reserved = " chưa  phân LOẠI ";

  test.each([
    ["composed", reserved.normalize("NFC")],
    ["decomposed", reserved.normalize("NFD")],
  ])(
    "of a category may not be the reserved one, %s",
    async (_, value) => {
      answer = saved(success);
      expect(await run("category", value)).toBe("duplicate");
      expect(requests).toEqual([]);
    },
  );

  test("of a tag may be the category's reserved one", async () => {
    answer = saved(success);
    expect(await run("tag", reserved)).toBeNull();
    expect(JSON.parse(requests[0].body)).toEqual({ name: reserved.trim() });
  });
});

test("finds no problem in an ordinary name", () => {
  expect(findNameProblem("category", "Chưa phân loại 2")).toBeNull();
  expect(findNameProblem("tag", "Lịch sử")).toBeNull();
});

test.each<[LabelKind, LabelProblem, string]>([
  ["category", "empty", "Nhập tên category."],
  ["tag", "empty", "Nhập tên tag."],
  ["category", "too-long", "Tên dài tối đa 50 ký tự."],
  ["tag", "too-long", "Tên dài tối đa 50 ký tự."],
  [
    "category",
    "duplicate",
    "Đã có category này. Tên không phân biệt chữ hoa và chữ thường.",
  ],
  [
    "tag",
    "duplicate",
    "Đã có tag này. Tên không phân biệt chữ hoa và chữ thường.",
  ],
  [
    "category",
    "refused",
    "Tên này có ký tự không dùng được. Sửa lại rồi thử lại.",
  ],
  ["tag", "refused", "Tên này có ký tự không dùng được. Sửa lại rồi thử lại."],
  [
    "category",
    "gone",
    "Mục này không còn nữa. Tải lại trang để xem danh sách mới.",
  ],
  ["tag", "gone", "Mục này không còn nữa. Tải lại trang để xem danh sách mới."],
  [
    "category",
    "signed-out",
    "Phiên đăng nhập đã hết hạn. Đăng nhập lại rồi thử lại.",
  ],
  [
    "tag",
    "signed-out",
    "Phiên đăng nhập đã hết hạn. Đăng nhập lại rồi thử lại.",
  ],
  [
    "category",
    "not-saved",
    "Chưa lưu được thay đổi. Kiểm tra kết nối rồi thử lại.",
  ],
  [
    "tag",
    "not-saved",
    "Chưa lưu được thay đổi. Kiểm tra kết nối rồi thử lại.",
  ],
])("says for a %s that is %s: %s", (kind, problem, message) => {
  expect(labelMessage(kind, problem)).toBe(message);
});
