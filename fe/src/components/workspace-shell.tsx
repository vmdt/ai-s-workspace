import Link from "next/link";
import type { ReactNode } from "react";
import type { CurrentUser } from "@/lib/session";
import { AddKeyword } from "./add-keyword";
import { SessionRenewal } from "./session-renewal";
import { SignOutButton } from "./sign-out-button";

const menu = [
  { href: "/library", label: "Thư viện" },
  { href: "/enrichment", label: "Tiến độ AI" },
  { href: "/categories", label: "Category và tag" },
];

/** The frame around every signed-in page. */
export function WorkspaceShell({
  user,
  current,
  children,
}: {
  user: CurrentUser;
  /** The menu item for this page, if it has one. */
  current?: string;
  children: ReactNode;
}) {
  return (
    <div className="flex min-h-dvh flex-col md:flex-row">
      <SessionRenewal />
      <aside className="flex flex-col gap-1 border-b border-line bg-white px-3.5 py-5 md:w-58 md:shrink-0 md:border-r md:border-b-0">
        <p className="px-3 pb-3.5 font-bold">AI Study Workspace</p>
        <AddKeyword />
        <nav aria-label="Chính">
          {menu.map(({ href, label }) => (
            <Link
              key={href}
              href={href}
              aria-current={href === current ? "page" : undefined}
              className="flex min-h-11 items-center rounded-lg px-3 text-[15px] font-medium aria-[current=page]:bg-active aria-[current=page]:font-semibold aria-[current=page]:text-primary"
            >
              {label}
            </Link>
          ))}
        </nav>
        <div className="flex flex-col md:mt-auto">
          <p className="px-3 text-sm break-words text-muted">{user.email}</p>
          <SignOutButton />
        </div>
      </aside>
      <main className="flex min-w-0 flex-1 flex-col gap-5 px-8 py-7 max-md:px-4">
        {children}
      </main>
    </div>
  );
}
