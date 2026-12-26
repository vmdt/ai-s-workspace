import { drizzle } from "drizzle-orm/node-postgres";
import { Pool } from "pg";
import { env } from "../env";
import * as schema from "./schema";

const globalForDb = globalThis as typeof globalThis & { dbPool?: Pool };

export const pool =
  globalForDb.dbPool ?? new Pool({ connectionString: env.DATABASE_URL });

// Hot reload re-evaluates this module; reuse the pool instead of opening more.
if (process.env.NODE_ENV === "development") globalForDb.dbPool = pool;

export const db = drizzle(pool, { schema });
