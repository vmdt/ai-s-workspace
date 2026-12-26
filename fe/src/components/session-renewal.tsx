"use client";

import { useEffect } from "react";
import { authClient } from "@/lib/auth-client";

/** Extends the session and its cookie, which a server-rendered page cannot. */
export function SessionRenewal() {
  useEffect(() => {
    // Nothing to do on failure: the next page visit tries again.
    authClient.getSession().catch(() => {});
  }, []);
  return null;
}
