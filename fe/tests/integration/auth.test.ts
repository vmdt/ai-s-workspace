import { eq } from "drizzle-orm";
import { beforeEach, expect, test } from "vitest";
import { auth } from "@/server/auth";
import { db } from "@/server/db";
import { session, user } from "@/server/db/schema";
import {
  authRequest,
  cookieFrom,
  insertAccount,
  resetDatabase,
} from "./helpers";

const email = "a@example.test";
const password = "correct-password";
const day = 24 * 60 * 60 * 1000;
let userId: string;

beforeEach(async () => {
  await resetDatabase();
  userId = await insertAccount(email, password);
});

function signIn(body: { email: string; password: string }, ip?: string) {
  return authRequest("/sign-in/email", { body, ip });
}

async function signedInCookie(): Promise<string> {
  const response = await signIn({ email, password });
  expect(response.status).toBe(200);
  return cookieFrom(response);
}

async function setExpiry(fromNow: number): Promise<Date> {
  const expiresAt = new Date(Date.now() + fromNow);
  await db.update(session).set({ expiresAt }).where(eq(session.userId, userId));
  return expiresAt;
}

async function storedExpiry(): Promise<number> {
  const [row] = await db.select().from(session);
  return row.expiresAt.getTime();
}

function readSession(cookie: string, disableRefresh = false) {
  return auth.api.getSession({
    headers: new Headers({ cookie }),
    query: { disableRefresh },
  });
}

test("the correct password opens a session", async () => {
  const cookie = await signedInCookie();
  expect(cookie).toContain("session_token=");
  expect(await db.select().from(session)).toHaveLength(1);
  expect((await readSession(cookie))?.user.id).toBe(userId);
});

test("a wrong password and an unknown email look the same", async () => {
  const wrong = await signIn({ email, password: "wrong-password" });
  const unknown = await signIn({ email: "x@example.test", password });
  expect(wrong.status).toBe(401);
  expect(unknown.status).toBe(401);
  expect(await unknown.text()).toBe(await wrong.text());
});

test("nobody can sign up through the endpoint", async () => {
  const response = await authRequest("/sign-up/email", {
    body: { email: "new@example.test", password: "long-enough-password", name: "New" },
  });
  expect(response.status).toBe(400);
  expect(await db.select().from(user)).toHaveLength(1);
});

test("the 6th attempt in a minute is refused, per IP address", async () => {
  const wrong = { email, password: "wrong-password" };
  for (let attempt = 1; attempt <= 5; attempt++) {
    expect((await signIn(wrong, "203.0.113.5")).status).toBe(401);
  }
  expect((await signIn(wrong, "203.0.113.5")).status).toBe(429);
  expect((await signIn(wrong, "203.0.113.6")).status).toBe(401);
});

test("the session endpoint renews both the session and the cookie", async () => {
  const cookie = await signedInCookie();
  await setExpiry(5 * day);

  const response = await authRequest("/get-session", { cookie });

  expect(await storedExpiry()).toBeGreaterThan(Date.now() + 6.9 * day);
  expect(cookieFrom(response)).toContain("session_token=");
});

test("reading without refresh leaves the expiry alone", async () => {
  const cookie = await signedInCookie();
  const expiresAt = await setExpiry(5 * day);

  expect((await readSession(cookie, true))?.user.id).toBe(userId);
  expect(await storedExpiry()).toBe(expiresAt.getTime());
});

test("an expired session is not signed in", async () => {
  const cookie = await signedInCookie();
  await setExpiry(-1000);
  expect(await readSession(cookie, true)).toBeNull();
});

test("a deleted session stops working at once", async () => {
  const cookie = await signedInCookie();
  await db.delete(session);
  expect(await readSession(cookie, true)).toBeNull();
});
