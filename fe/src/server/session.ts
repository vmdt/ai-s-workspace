import { headers } from "next/headers";
import { redirect } from "next/navigation";
import { signInPath } from "@/lib/return-path";
import { auth } from "./auth";

export type CurrentUser = { id: string; name: string; email: string };

export async function getCurrentUser(): Promise<CurrentUser | null> {
  const session = await auth.api.getSession({
    headers: await headers(),
    // A page cannot send a renewed cookie, so it must not renew the session
    // either. SessionRenewal does both through the auth endpoint.
    query: { disableRefresh: true },
  });
  if (!session) return null;

  const { id, name, email } = session.user;
  return { id, name, email };
}

/** Call this in every page that needs sign-in, before reading any data. */
export async function requireUser(returnTo: string): Promise<CurrentUser> {
  const user = await getCurrentUser();
  if (!user) redirect(signInPath(returnTo));
  return user;
}
