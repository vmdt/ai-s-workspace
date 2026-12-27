import type { Metadata } from "next";
import { KeywordLink } from "@/components/keyword-link";
import { WorkspaceShell } from "@/components/workspace-shell";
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
          {keywords.map(({ id, text, createdAt, studyStatus }) => (
            <li
              key={id}
              className="flex items-center justify-between gap-4 px-4 py-1"
            >
              <KeywordLink id={id} text={text} />
              <span className="ml-auto flex-none rounded-md bg-active px-2.25 py-0.75 text-[13px] leading-[18px] font-medium whitespace-nowrap text-primary">
                {statusLabels[studyStatus]}
              </span>
              <time
                dateTime={createdAt.toISOString()}
                className="shrink-0 text-sm whitespace-nowrap text-muted"
              >
                {formatDate(createdAt)}
              </time>
            </li>
          ))}
        </ul>
      )}
    </WorkspaceShell>
  );
}
