"use client";

import { useState } from "react";
import { authClient } from "@/lib/auth-client";

export function SignOutButton() {
  const [sending, setSending] = useState(false);
  const [failed, setFailed] = useState(false);

  async function signOut() {
    setSending(true);
    setFailed(false);
    try {
      const { error } = await authClient.signOut();
      if (!error) {
        // A full page load, so no private data stays in memory.
        // eslint-disable-next-line @next/next/no-location-assign-relative-destination
        window.location.assign("/sign-in");
        return;
      }
    } catch {
      // Reported below, like an error response.
    }
    setFailed(true);
    setSending(false);
  }

  return (
    <>
      <button
        type="button"
        onClick={signOut}
        disabled={sending}
        className="min-h-11 rounded-lg px-3 text-left text-sm font-semibold text-primary disabled:opacity-60"
      >
        Đăng xuất
      </button>
      {failed && (
        <p role="alert" className="px-3 text-sm text-danger">
          Chưa đăng xuất được. Hãy thử lại.
        </p>
      )}
    </>
  );
}
