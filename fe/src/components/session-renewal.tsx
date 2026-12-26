"use client";

import { useEffect } from "react";
import { api } from "@/lib/api/browser";

/** Extends the session and its cookie, which a server-rendered page cannot. */
export function SessionRenewal() {
  useEffect(() => {
    // Nothing to do on failure: the next page visit tries again.
    api.POST("/api/auth/renew").catch(() => {});
  }, []);
  return null;
}
