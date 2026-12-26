import { inArray } from "drizzle-orm";
import { createAccount } from "../src/server/accounts";
import { db } from "../src/server/db";
import { keyword, user } from "../src/server/db/schema";
import { env } from "../src/server/env";
import { run } from "./run";

const samples = [
  {
    email: "an@example.test",
    name: "An",
    keywords: ["Spaced repetition", "Machine Learning", "Quang hợp", "Lạm phát"],
  },
  {
    email: "binh@example.test",
    name: "Bình",
    keywords: ["Zettelkasten", "Opportunity cost", "Collocation", "Học máy"],
  },
];

void run(async () => {
  const { hostname } = new URL(env.DATABASE_URL);
  if (!["localhost", "127.0.0.1", "[::1]"].includes(hostname)) {
    throw new Error(
      `Sample data is only for a local database, not "${hostname}".`,
    );
  }

  await db.delete(user).where(inArray(user.email, samples.map((s) => s.email)));

  for (const { email, name, keywords } of samples) {
    const { userId, password } = await createAccount({ email, name });
    const now = Date.now();
    await db.insert(keyword).values(
      keywords.map((text, daysAgo) => ({
        userId,
        text,
        createdAt: new Date(now - daysAgo * 24 * 60 * 60 * 1000),
      })),
    );
    console.log(`${email}  ${password}`);
  }
});
