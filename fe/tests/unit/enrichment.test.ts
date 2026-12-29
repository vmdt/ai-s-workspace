import { describe, expect, test } from "vitest";
import {
  type Enrichment,
  enrichmentDetail,
  enrichmentLabel,
  isUnfinished,
  pendingRuns,
  siteName,
} from "@/lib/enrichment";

const run = (
  state: Enrichment["state"],
  step: Enrichment["step"] = null,
  error_code: Enrichment["error_code"] = null,
): Enrichment => ({ state, step, error_code });

test.each<[Enrichment, string, string]>([
  [run("queued"), "Đang chờ", "Sẽ tự chạy khi đến lượt."],
  [
    run("processing", "searching"),
    "Đang xử lý",
    "Đang tìm nguồn, bước 1 / 2",
  ],
  [
    run("processing", "writing"),
    "Đang xử lý",
    "Đang viết định nghĩa, bước 2 / 2",
  ],
  [run("succeeded"), "Xong", "Có định nghĩa và nguồn."],
])("names the run %o", (enrichment, label, detail) => {
  expect(enrichmentLabel(enrichment)).toBe(label);
  expect(enrichmentDetail(enrichment)).toBe(detail);
});

// A new code in the API fails typecheck here.
const reasons: Record<NonNullable<Enrichment["error_code"]>, string> = {
  SEARCH_UNAVAILABLE: "Dịch vụ tìm kiếm không phản hồi sau 3 lần thử.",
  AI_UNAVAILABLE: "Dịch vụ AI không phản hồi sau 3 lần thử.",
  NO_SOURCES: "Không tìm thấy nguồn phù hợp cho keyword này.",
  AI_REFUSED: "AI không viết được định nghĩa cho keyword này.",
  REQUEST_REJECTED: "Dịch vụ tìm kiếm hoặc AI không nhận keyword này.",
  INTERRUPTED: "Quá trình xử lý bị gián đoạn nhiều lần.",
};

test.each(Object.entries(reasons))("gives the reason of %s", (code, reason) => {
  const failed = run("failed", null, code as Enrichment["error_code"]);
  expect(enrichmentLabel(failed)).toBe("Lỗi");
  expect(enrichmentDetail(failed)).toBe(reason);
});

test.each([
  ["failed without a reason", run("failed")],
  ["processing without a step", run("processing")],
])("still gives text for a run that is %s", (_, enrichment) => {
  expect(enrichmentDetail(enrichment)).toMatch(/\S/);
});

test("counts only queued and processing runs as unfinished", () => {
  expect(isUnfinished(run("queued"))).toBe(true);
  expect(isUnfinished(run("processing", "writing"))).toBe(true);
  expect(isUnfinished(run("succeeded"))).toBe(false);
  expect(isUnfinished(run("failed", null, "NO_SOURCES"))).toBe(false);
  expect(isUnfinished(null)).toBe(false);
});

test("keeps only the unfinished runs, as state and step", () => {
  const items = [
    { keywordId: "queued", enrichment: run("queued") },
    { keywordId: "searching", enrichment: run("processing", "searching") },
    { keywordId: "writing", enrichment: run("processing", "writing") },
    { keywordId: "done", enrichment: run("succeeded") },
    { keywordId: "failed", enrichment: run("failed", null, "NO_SOURCES") },
    { keywordId: "never", enrichment: null },
  ];
  expect(pendingRuns(items)).toStrictEqual({
    queued: "queued:",
    searching: "processing:searching",
    writing: "processing:writing",
  });
});

describe("siteName", () => {
  test.each([
    ["https://www.example.com/bai?x=1", "example.com"],
    ["https://vi.wikipedia.org/wiki/Quang_h%E1%BB%A3p", "vi.wikipedia.org"],
    ["http://wwwexample.com", "wwwexample.com"],
    ["https://docs.www.example.com/", "docs.www.example.com"],
  ])("names the site of %s", (url, name) => {
    expect(siteName(url)).toBe(name);
  });

  test.each(["https://exa mple.com/", "http://[", "www.example.com"])(
    "returns %s as it is, as URL cannot parse it",
    (address) => {
      expect(siteName(address)).toBe(address);
    },
  );
});
