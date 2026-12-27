import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { WorkspaceShell } from "@/components/workspace-shell";
import { formatDate } from "@/lib/format-date";
import { isLink } from "@/lib/is-link";
import { getKeyword } from "@/lib/keywords";
import { requireUser } from "@/lib/session";

export const metadata: Metadata = { title: "Keyword" };

// No loading.tsx here: it would send status 200 before notFound() can run.
export default async function KeywordPage({
  params,
}: PageProps<"/keywords/[id]">) {
  const { id } = await params;
  const user = await requireUser(`/keywords/${id}`);
  const keyword = await getKeyword(id);
  if (!keyword) notFound();
  const link = isLink(keyword.text);

  return (
    <WorkspaceShell user={user}>
      <Link
        href="/library"
        className="flex min-h-11 items-center self-start text-sm font-semibold text-primary"
      >
        Về thư viện
      </Link>
      <h1
        className={`text-[26px] leading-[34px] font-bold tracking-[-0.01em] wrap-anywhere ${link ? "line-clamp-3" : ""}`}
      >
        {keyword.text}
      </h1>
      <p className="text-sm text-muted">
        Ngày thêm:{" "}
        <time dateTime={keyword.createdAt.toISOString()}>
          {formatDate(keyword.createdAt)}
        </time>
      </p>
      {link && (
        <a
          href={keyword.text}
          target="_blank"
          rel="noopener noreferrer"
          className="flex min-h-11 items-center self-start rounded-lg bg-primary px-4 text-sm font-semibold text-white"
        >
          Mở liên kết
        </a>
      )}
    </WorkspaceShell>
  );
}
