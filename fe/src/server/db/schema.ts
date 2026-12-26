import { sql } from "drizzle-orm";
import {
  check,
  index,
  pgTable,
  text,
  timestamp,
  unique,
  uuid,
} from "drizzle-orm/pg-core";
import { user } from "./auth-schema";

export * from "./auth-schema";

export const keyword = pgTable(
  "keyword",
  {
    id: uuid("id").primaryKey().defaultRandom(),
    userId: text("user_id")
      .notNull()
      .references(() => user.id, { onDelete: "cascade" }),
    text: text("text").notNull(),
    createdAt: timestamp("created_at", { withTimezone: true })
      .notNull()
      .defaultNow(),
  },
  (table) => [
    // Lets later tables use foreign keys that include the owner.
    unique("keyword_user_id_id_unique").on(table.userId, table.id),
    index("keyword_user_id_created_at_idx").on(table.userId, table.createdAt),
    check("keyword_text_not_blank", sql`${table.text} ~ '\\S'`),
  ],
);
