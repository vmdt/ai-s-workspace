import type { Metadata } from "next";
import { WorkspaceShell } from "@/components/workspace-shell";
import { listCategories, listTags } from "@/lib/labels";
import { requireUser } from "@/lib/session";
import { LabelLists } from "./label-list";

export const metadata: Metadata = { title: "Category và tag" };

export default async function CategoriesPage() {
  const user = await requireUser("/categories");
  const [categories, tags] = await Promise.all([listCategories(), listTags()]);

  return (
    <WorkspaceShell user={user} current="/categories">
      <h1 className="text-[26px] leading-[34px] font-bold tracking-[-0.01em] wrap-anywhere">
        Category và tag
      </h1>
      <LabelLists
        categories={categories.items}
        uncategorizedCount={categories.uncategorizedCount}
        tags={tags}
      />
    </WorkspaceShell>
  );
}
