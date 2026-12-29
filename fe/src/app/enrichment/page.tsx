import type { Metadata } from "next";
import { EnrichmentStatus } from "@/components/enrichment-status";
import { EnrichmentUpdates } from "@/components/enrichment-updates";
import { KeywordLink } from "@/components/keyword-link";
import { WorkspaceShell } from "@/components/workspace-shell";
import { enrichmentDetail, pendingRuns } from "@/lib/enrichment";
import { listProgress } from "@/lib/keywords";
import { requireUser } from "@/lib/session";

export const metadata: Metadata = { title: "Tiến độ AI" };

// Below lg each row is a block.
const header = "px-4 py-2.5 text-left text-sm font-semibold text-muted";
const cell =
  "block max-w-full min-w-0 lg:table-cell lg:border-t lg:border-line lg:px-4 lg:py-1 lg:align-middle";

export default async function EnrichmentPage() {
  const user = await requireUser("/enrichment");
  const runs = await listProgress();
  const pending = pendingRuns(runs);

  return (
    <WorkspaceShell user={user} current="/enrichment">
      <h1
        id="progress-title"
        className="text-[26px] leading-[34px] font-bold tracking-[-0.01em]"
      >
        Tiến độ AI
      </h1>
      {Object.keys(pending).length > 0 && (
        <p className="text-sm text-muted">
          Bạn có thể rời trang. Quá trình vẫn tiếp tục.
        </p>
      )}
      {runs.length === 0 ? (
        <p className="rounded-xl border border-line bg-white p-5 text-muted">
          Chưa có keyword nào được xử lý.
        </p>
      ) : (
        // The roles keep it a table for screen readers when the rows are blocks.
        <table
          role="table"
          aria-labelledby="progress-title"
          className="block rounded-xl border border-line bg-white lg:table lg:w-full lg:table-fixed lg:border-separate lg:border-spacing-0"
        >
          <thead role="rowgroup" className="max-lg:sr-only">
            <tr role="row">
              <th role="columnheader" scope="col" className={header}>
                Keyword
              </th>
              <th role="columnheader" scope="col" className={`w-38 ${header}`}>
                Tiến độ AI
              </th>
              <th role="columnheader" scope="col" className={header}>
                Chi tiết
              </th>
            </tr>
          </thead>
          <tbody role="rowgroup" className="block lg:table-row-group">
            {runs.map(({ keywordId, keywordText, enrichment }) => (
              <tr
                key={keywordId}
                role="row"
                className="flex flex-col items-start gap-1 px-4 pt-1 pb-3 not-first:border-t not-first:border-line lg:table-row"
              >
                <td role="cell" className={cell}>
                  <KeywordLink id={keywordId} text={keywordText} />
                </td>
                <td role="cell" className={cell}>
                  <EnrichmentStatus enrichment={enrichment} />
                </td>
                <td role="cell" className={`pt-0.5 text-sm text-muted ${cell}`}>
                  {enrichmentDetail(enrichment)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <EnrichmentUpdates pending={pending} />
    </WorkspaceShell>
  );
}
