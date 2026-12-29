import type { Metadata } from "next";
import { EnrichmentStatus } from "@/components/enrichment-status";
import { EnrichmentUpdates } from "@/components/enrichment-updates";
import { KeywordLink } from "@/components/keyword-link";
import { WorkspaceShell } from "@/components/workspace-shell";
import { pendingRuns } from "@/lib/enrichment";
import { formatDate } from "@/lib/format-date";
import { type Keyword, listKeywords } from "@/lib/keywords";
import { requireUser } from "@/lib/session";

export const metadata: Metadata = { title: "Thư viện" };

const statusLabels: Record<Keyword["studyStatus"], string> = {
  new: "New",
  learning: "Learning",
  mastered: "Mastered",
};

export default async function LibraryPage() {
  const user = await requireUser("/library");
  const keywords = await listKeywords();

  return (
    <WorkspaceShell user={user} current="/library">
      <h1 className="text-[26px] leading-[34px] font-bold tracking-[-0.01em]">
        Thư viện
      </h1>
      {keywords.length === 0 ? (
        <p className="rounded-xl border border-line bg-white p-5 text-muted">
          Thư viện của bạn đang trống.
        </p>
      ) : (
        <ul className="divide-y divide-line rounded-xl border border-line bg-white">
          {keywords.map(({ id, text, createdAt, studyStatus, enrichment }) => (
            // Below lg the statuses and the date go under the keyword.
            <li
              key={id}
              className="flex flex-wrap items-center gap-x-2.5 gap-y-1 px-4 pt-1 pb-3 lg:flex-nowrap lg:gap-4 lg:py-1"
            >
              <div className="min-w-0 basis-full lg:mr-auto lg:basis-auto">
                <KeywordLink id={id} text={text} />
              </div>
              {enrichment && <EnrichmentStatus enrichment={enrichment} />}
              <span className="flex-none rounded-md bg-active px-2.25 py-0.75 text-[13px] leading-[18px] font-medium whitespace-nowrap text-primary">
                {statusLabels[studyStatus]}
              </span>
              <time
                dateTime={createdAt.toISOString()}
                className="ml-auto shrink-0 text-sm whitespace-nowrap text-muted lg:ml-0"
              >
                {formatDate(createdAt)}
              </time>
            </li>
          ))}
        </ul>
      )}
      <EnrichmentUpdates
        pending={pendingRuns(
          keywords.map(({ id, enrichment }) => ({
            keywordId: id,
            enrichment,
          })),
        )}
      />
    </WorkspaceShell>
  );
}
