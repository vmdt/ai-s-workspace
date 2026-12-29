"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState, useTransition } from "react";
import { watchProgress } from "@/lib/watch-progress";

/** Refreshes the page when a run moves on, and can announce that one ended. */
export function EnrichmentUpdates({
  pending,
  announcement,
}: {
  pending: Record<string, string>;
  announcement?: string;
}) {
  const router = useRouter();
  const [refreshing, startRefresh] = useTransition();
  const waiting = Object.keys(pending).length > 0;
  const [wasWaiting, setWasWaiting] = useState(waiting);
  const [message, setMessage] = useState("");

  // Set during render, as React advises for a changed prop.
  if (waiting !== wasWaiting) {
    setWasWaiting(waiting);
    setMessage(waiting ? "" : (announcement ?? ""));
  }

  useEffect(() => {
    if (refreshing || Object.keys(pending).length === 0) return;
    return watchProgress(pending, () => startRefresh(() => router.refresh()));
  }, [pending, refreshing, router]);

  if (announcement === undefined) return null;
  // In the page before its text is, so that screen readers announce the change.
  return (
    <p role="status" className="sr-only">
      {message}
    </p>
  );
}
