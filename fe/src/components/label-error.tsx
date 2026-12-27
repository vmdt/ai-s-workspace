"use client";

import { usePathname } from "next/navigation";
import {
  type LabelKind,
  labelMessage,
  type LabelProblem,
} from "@/lib/label-requests";
import { signInPath } from "@/lib/return-path";

/** The error box under a category or tag control. */
export function LabelError({
  id,
  kind,
  problem,
  attempt,
  className = "",
}: {
  id: string;
  kind: LabelKind;
  problem: LabelProblem;
  /** Changes with every request, so the same error is announced again. */
  attempt: number;
  className?: string;
}) {
  const pathname = usePathname();

  return (
    <p
      key={attempt}
      id={id}
      role="alert"
      className={`rounded-lg bg-danger-soft px-3 py-2.5 text-sm text-danger ${className}`}
    >
      {problem === "signed-out" ? (
        <>
          Phiên đăng nhập đã hết hạn.{" "}
          {/* A new tab, so that the typed text stays here. The padding makes a
              44 px target without moving the lines. */}
          <a
            href={signInPath(pathname)}
            target="_blank"
            rel="noopener"
            className="-my-3 inline-block py-3 font-semibold underline underline-offset-2"
          >
            Đăng nhập lại
          </a>{" "}
          rồi thử lại.
        </>
      ) : (
        labelMessage(kind, problem)
      )}
    </p>
  );
}
