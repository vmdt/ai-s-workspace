import { beforeEach, expect, test } from "vitest";
import { createAccount, resetPassword } from "@/server/accounts";
import { auth } from "@/server/auth";
import { db } from "@/server/db";
import { account, user } from "@/server/db/schema";
import { authRequest, cookieFrom, resetDatabase } from "./helpers";

beforeEach(resetDatabase);

const an = { email: "an@example.test", name: "An" };

function signIn(email: string, password: string) {
  return authRequest("/sign-in/email", { body: { email, password } });
}

test("a new account can sign in with the generated password", async () => {
  const { userId, password } = await createAccount(an);

  expect(password).toMatch(/^[A-Za-z0-9]{20}$/);
  const response = await signIn(an.email, password);
  expect(response.status).toBe(200);
  expect((await response.json()).user.id).toBe(userId);
});

test("each account gets a different password", async () => {
  const first = await createAccount(an);
  const second = await createAccount({ email: "b@example.test", name: "B" });
  expect(first.password).not.toBe(second.password);
});

test("the email is stored trimmed and in lowercase", async () => {
  await createAccount({ email: " An@Example.TEST ", name: " An " });
  const [stored] = await db.select().from(user);
  expect(stored).toMatchObject({ email: "an@example.test", name: "An" });
});

test("a used email is refused and the account stays as it was", async () => {
  const { password } = await createAccount(an);

  await expect(
    createAccount({ email: "AN@example.test", name: "Other" }),
  ).rejects.toMatchObject({ code: "EMAIL_TAKEN" });

  expect(await db.select().from(user)).toHaveLength(1);
  expect((await signIn(an.email, password)).status).toBe(200);
});

test.each([
  [{ email: "not-an-email", name: "An" }, "INVALID_EMAIL"],
  [{ email: "an@example.test", name: "  " }, "INVALID_NAME"],
])("invalid input %j is refused", async (input, code) => {
  await expect(createAccount(input)).rejects.toMatchObject({ code });
  expect(await db.select().from(user)).toHaveLength(0);
  expect(await db.select().from(account)).toHaveLength(0);
});

test("a reset replaces the password and ends open sessions", async () => {
  const { password: oldPassword } = await createAccount(an);
  const cookie = cookieFrom(await signIn(an.email, oldPassword));
  const headers = new Headers({ cookie });
  expect(await auth.api.getSession({ headers })).not.toBeNull();

  const { password: newPassword } = await resetPassword("AN@example.test");

  expect(await auth.api.getSession({ headers })).toBeNull();
  expect((await signIn(an.email, oldPassword)).status).toBe(401);
  expect((await signIn(an.email, newPassword)).status).toBe(200);
});

test("resetting an unknown email is refused", async () => {
  await expect(resetPassword("x@example.test")).rejects.toMatchObject({
    code: "NOT_FOUND",
  });
});
