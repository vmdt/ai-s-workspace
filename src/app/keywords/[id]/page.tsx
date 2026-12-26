import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { WorkspaceShell } from "@/components/workspace-shell";
import { formatDate } from "@/lib/format-date";
import { getKeyword } from "@/server/keywords";
import { requireUser } from "@/server/session";

export const metadata: Metadata = { title: "Keyword" };

// No loading.tsx here: it would send status 200 before notFound() can run.
export default async function KeywordPage({
  params,
}: PageProps<"/keywords/[id]">) {
  const { id } = await params;
  const user = await requireUser(`/keywords/${id}`);
  const keyword = await getKeyword(user.id, id);
  if (!keyword) notFound();

  return (
    <WorkspaceShell user={user}>
      <Link
        href="/library"
        className="flex min-h-11 items-center self-start text-sm font-semibold text-primary"
      >
        Về thư viện
      </Link>
      <h1 className="text-[26px] leading-[34px] font-bold tracking-[-0.01em] wrap-anywhere">
        {keyword.text}
      </h1>
      <p className="text-sm text-muted">
        Ngày thêm:{" "}
        <time dateTime={keyword.createdAt.toISOString()}>
          {formatDate(keyword.createdAt)}
        </time>
      </p>
    </WorkspaceShell>
  );
}
