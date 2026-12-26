import { cookies } from "next/headers";
import createClient from "openapi-fetch";
import { apiUrl } from "@/lib/env";
import type { paths } from "./schema";

const timeoutMs = 10_000;

export async function getSessionToken(): Promise<string | undefined> {
  return (await cookies()).get("session")?.value;
}

/**
 * For server components. Create one client per request: the timeout starts here.
 * The session cookie is the only thing passed on from the visitor.
 */
export async function createServerApi() {
  const token = await getSessionToken();
  return createClient<paths>({
    baseUrl: apiUrl(),
    cache: "no-store",
    signal: AbortSignal.timeout(timeoutMs),
    // cookies() decodes the value. Encoding it again leaves a real token
    // unchanged and stops a hostile one from adding a cookie or breaking fetch.
    headers: token ? { cookie: `session=${encodeURIComponent(token)}` } : {},
  });
}

/** Names the endpoint and status only: a body or cookie may be private. */
export function unexpectedAnswer(endpoint: string, response: Response): Error {
  return new Error(`${endpoint} answered with status ${response.status}`);
}
