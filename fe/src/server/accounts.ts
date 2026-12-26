import { randomInt } from "node:crypto";
import { eq } from "drizzle-orm";
import { z } from "zod";
import { auth } from "./auth";
import { db } from "./db";
import { user } from "./db/schema";

const messages = {
  INVALID_EMAIL: "The email is not valid.",
  INVALID_NAME: "The name is empty.",
  EMAIL_TAKEN: "An account with this email already exists.",
  NOT_FOUND: "No account has this email.",
};

export class AccountError extends Error {
  constructor(readonly code: keyof typeof messages) {
    super(messages[code]);
    this.name = "AccountError";
  }
}

const alphabet =
  "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789";

function generatePassword(): string {
  return Array.from({ length: 20 }, () => alphabet[randomInt(alphabet.length)])
    .join("");
}

function normalizeEmail(email: string): string {
  return email.trim().toLowerCase();
}

export async function createAccount(input: {
  email: string;
  name: string;
}): Promise<{ userId: string; password: string }> {
  const email = normalizeEmail(input.email);
  const name = input.name.trim();
  if (!z.email().safeParse(email).success) {
    throw new AccountError("INVALID_EMAIL");
  }
  if (!name) throw new AccountError("INVALID_NAME");

  const { internalAdapter, password: hasher } = await auth.$context;
  if (await internalAdapter.findUserByEmail(email)) {
    throw new AccountError("EMAIL_TAKEN");
  }

  const password = generatePassword();
  const hash = await hasher.hash(password);
  const { id: userId } = await internalAdapter.createUser(
    { email, name, emailVerified: true },
    { method: "admin" },
  );
  try {
    await internalAdapter.linkAccount({
      userId,
      accountId: userId,
      providerId: "credential",
      password: hash,
    });
  } catch (error) {
    // Without a password the account is unusable and would block the email.
    await db.delete(user).where(eq(user.id, userId));
    throw error;
  }
  return { userId, password };
}

export async function resetPassword(
  email: string,
): Promise<{ password: string }> {
  const { internalAdapter, password: hasher } = await auth.$context;
  const found = await internalAdapter.findUserByEmail(normalizeEmail(email));
  if (!found) throw new AccountError("NOT_FOUND");

  const password = generatePassword();
  await internalAdapter.updatePassword(
    found.user.id,
    await hasher.hash(password),
  );
  await internalAdapter.deleteUserSessions(found.user.id);
  return { password };
}
