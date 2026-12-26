import { randomUUID } from "node:crypto";
import { sql } from "drizzle-orm";
import { db } from "@/server/db";
import { user } from "@/server/db/schema";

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
