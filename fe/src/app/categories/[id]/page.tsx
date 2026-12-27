import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { KeywordLink } from "@/components/keyword-link";
import { WorkspaceShell } from "@/components/workspace-shell";
import { formatDate } from "@/lib/format-date";
import { getCategory } from "@/lib/labels";
import { requireUser } from "@/lib/session";

export const metadata: Metadata = { title: "Category" };

// No loading.tsx here: it would send status 200 before notFound() can run.
export default async function CategoryPage({
  params,
}: PageProps<"/categories/[id]">) {
  const { id } = await params;
  const user = await requireUser(`/categories/${id}`);
  const category = await getCategory(id);
  if (!category) notFound();

  return (
    <WorkspaceShell user={user} current="/categories">
      <Link
        href="/categories"
        className="flex min-h-11 items-center self-start text-sm font-semibold text-primary"
      >
        Về category và tag
      </Link>
      <h1 className="text-[26px] leading-[34px] font-bold tracking-[-0.01em] wrap-anywhere">
        {category.name}
      </h1>
      <ul className="divide-y divide-line rounded-xl border border-line bg-white">
        {category.keywords.length === 0 && (
          <li className="p-4 text-[15px] leading-[22px] text-muted">
            Chưa có keyword nào trong category này.
          </li>
        )}
        {category.keywords.map(({ id, text, createdAt }) => (
          <li
            key={id}
            className="flex items-center justify-between gap-4 px-4 py-1"
          >
            <KeywordLink id={id} text={text} />
            <time
              dateTime={createdAt.toISOString()}
              className="shrink-0 text-sm whitespace-nowrap text-muted"
            >
              {formatDate(createdAt)}
            </time>
          </li>
        ))}
      </ul>
    </WorkspaceShell>
  );
}
