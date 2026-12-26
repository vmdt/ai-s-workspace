import { randomUUID } from "node:crypto";
import { hashPassword } from "better-auth/crypto";
import { sql } from "drizzle-orm";
import { auth } from "@/server/auth";
import { db } from "@/server/db";
import { account, user } from "@/server/db/schema";

export async function resetDatabase(): Promise<void> {
  const { rows } = await db.execute<{ name: string }>(
    sql`select current_database() as name`,
  );
  if (rows[0].name !== "ai_study_test") {
    throw new Error(`Refusing to clear database "${rows[0].name}"`);
  }
  await db.execute(
    sql`truncate "user", session, account, verification, rate_limit, keyword cascade`,
  );
}

/** Adds a user without a password and returns the ID. */
export async function insertUser(email: string): Promise<string> {
  const id = randomUUID();
  await db.insert(user).values({ id, email, name: email });
  return id;
}

/** Adds a user who can sign in with the password and returns the ID. */
export async function insertAccount(
  email: string,
  password: string,
): Promise<string> {
  const userId = await insertUser(email);
  await db.insert(account).values({
    id: randomUUID(),
    accountId: userId,
    providerId: "credential",
    userId,
    password: await hashPassword(password),
  });
  return userId;
}

const origin = "http://localhost:3000";

/** Sends an HTTP request to the auth endpoints, as a browser would. */
export function authRequest(
  path: string,
  init: { body?: unknown; ip?: string; cookie?: string } = {},
): Promise<Response> {
  const headers = new Headers({ origin, "x-real-ip": init.ip ?? "203.0.113.1" });
  if (init.cookie) headers.set("cookie", init.cookie);
  if (init.body) headers.set("content-type", "application/json");
  return auth.handler(
    new Request(`${origin}/api/auth${path}`, {
      method: init.body ? "POST" : "GET",
      headers,
      body: init.body ? JSON.stringify(init.body) : undefined,
    }),
  );
}

/** Turns a response's Set-Cookie headers into a Cookie header. */
export function cookieFrom(response: Response): string {
  return response.headers
    .getSetCookie()
    .map((cookie) => cookie.split(";")[0])
    .join("; ");
}
