import { redirect } from "next/navigation";
import {
  createServerApi,
  getSessionToken,
  unexpectedAnswer,
} from "@/lib/api/server";
import { signInPath } from "@/lib/return-path";

export type CurrentUser = { id: string; name: string; email: string };

export async function getCurrentUser(): Promise<CurrentUser | null> {
  // Without a cookie, the sign-in page opens even while the backend is down.
  if (!(await getSessionToken())) return null;

  const api = await createServerApi();
  const { data, response } = await api.GET("/api/auth/me");
  if (response.status === 401) return null;
  if (response.status !== 200 || !data) {
    throw unexpectedAnswer("GET /api/auth/me", response);
  }

  const { id, name, email } = data;
  return { id, name, email };
}

/** Call this in every page that needs sign-in, before reading any data. */
export async function requireUser(returnTo: string): Promise<CurrentUser> {
  const user = await getCurrentUser();
  if (!user) redirect(signInPath(returnTo));
  return user;
}
