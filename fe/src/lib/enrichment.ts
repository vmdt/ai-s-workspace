// Used by server and browser code, so it may import only types.
import type { components } from "@/lib/api/schema";

export type Enrichment = components["schemas"]["EnrichmentResponse"];
export type Summary = components["schemas"]["SummaryResponse"];

const labels: Record<Enrichment["state"], string> = {
  queued: "Đang chờ",
  processing: "Đang xử lý",
  succeeded: "Xong",
  failed: "Lỗi",
};

const steps: Record<NonNullable<Enrichment["step"]>, string> = {
  searching: "Đang tìm nguồn, bước 1 / 2",
  writing: "Đang viết định nghĩa, bước 2 / 2",
};

const reasons: Record<NonNullable<Enrichment["error_code"]>, string> = {
  SEARCH_UNAVAILABLE: "Dịch vụ tìm kiếm không phản hồi sau 3 lần thử.",
  AI_UNAVAILABLE: "Dịch vụ AI không phản hồi sau 3 lần thử.",
  NO_SOURCES: "Không tìm thấy nguồn phù hợp cho keyword này.",
  AI_REFUSED: "AI không viết được định nghĩa cho keyword này.",
  REQUEST_REJECTED: "Dịch vụ tìm kiếm hoặc AI không nhận keyword này.",
  INTERRUPTED: "Quá trình xử lý bị gián đoạn nhiều lần.",
};

export function isUnfinished(enrichment: Enrichment | null): boolean {
  return enrichment?.state === "queued" || enrichment?.state === "processing";
}

export function enrichmentLabel(enrichment: Enrichment): string {
  return labels[enrichment.state];
}

export function enrichmentDetail({
  state,
  step,
  error_code,
}: Enrichment): string {
  const details: Record<Enrichment["state"], string | null> = {
    queued: "Sẽ tự chạy khi đến lượt.",
    processing: step && steps[step],
    succeeded: "Có định nghĩa và nguồn.",
    failed: error_code && reasons[error_code],
  };
  // A missing step or reason leaves only the status to show.
  return details[state] ?? labels[state];
}

/** What is still running: keyword ID to `state:step`. */
export function pendingRuns(
  items: { keywordId: string; enrichment: Enrichment | null }[],
): Record<string, string> {
  return Object.fromEntries(
    items.flatMap(({ keywordId, enrichment }) =>
      enrichment && isUnfinished(enrichment)
        ? [[keywordId, `${enrichment.state}:${enrichment.step ?? ""}`]]
        : [],
    ),
  );
}

export function siteName(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    // The backend's rules for addresses are not exactly the browser's.
    return url;
  }
}
