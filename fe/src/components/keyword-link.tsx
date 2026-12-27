import Link from "next/link";
import { isLink } from "@/lib/is-link";

/** A keyword in a list, leading to its page. */
export function KeywordLink({ id, text }: { id: string; text: string }) {
  const link = isLink(text);
  return (
    <Link
      href={`/keywords/${id}`}
      title={link ? text : undefined}
      className="flex min-h-11 min-w-0 items-center text-[15px] font-semibold hover:text-primary"
    >
      {/* A link stays on one line; a keyword wraps. */}
      <span className={`min-w-0 ${link ? "truncate" : "wrap-anywhere"}`}>
        {text}
      </span>
    </Link>
  );
}
