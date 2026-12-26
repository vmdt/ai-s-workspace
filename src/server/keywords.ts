import { and, desc, eq } from "drizzle-orm";
import { z } from "zod";
import { db } from "./db";
import { keyword } from "./db/schema";

export type Keyword = { id: string; text: string; createdAt: Date };

const columns = {
  id: keyword.id,
  text: keyword.text,
  createdAt: keyword.createdAt,
};

export async function listKeywords(userId: string): Promise<Keyword[]> {
  return db
    .select(columns)
    .from(keyword)
    .where(eq(keyword.userId, userId))
    .orderBy(desc(keyword.createdAt), desc(keyword.id));
}

/** Returns null alike for a missing, malformed or someone else's ID. */
export async function getKeyword(
  userId: string,
  id: string,
): Promise<Keyword | null> {
  if (!z.uuid().safeParse(id).success) return null;

  const [found] = await db
    .select(columns)
    .from(keyword)
    .where(and(eq(keyword.userId, userId), eq(keyword.id, id)));
  return found ?? null;
}
