import type { Metadata } from "next";
import Link from "next/link";
import { WorkspaceShell } from "@/components/workspace-shell";
import { formatDate } from "@/lib/format-date";
import { listKeywords } from "@/server/keywords";
import { requireUser } from "@/server/session";

export const metadata: Metadata = { title: "Thư viện" };

export default async function LibraryPage() {
  const user = await requireUser("/library");
  const keywords = await listKeywords(user.id);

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
          {keywords.map(({ id, text, createdAt }) => (
            <li
              key={id}
              className="flex items-center justify-between gap-4 px-4 py-1"
            >
              <Link
                href={`/keywords/${id}`}
                className="flex min-h-11 min-w-0 items-center text-[15px] font-semibold hover:text-primary"
              >
                <span className="min-w-0 wrap-anywhere">{text}</span>
              </Link>
              <time
                dateTime={createdAt.toISOString()}
                className="shrink-0 text-sm text-muted"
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
