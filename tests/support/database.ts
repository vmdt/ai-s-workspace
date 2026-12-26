import { drizzle } from "drizzle-orm/node-postgres";
import { migrate } from "drizzle-orm/node-postgres/migrator";
import { Client } from "pg";

/** Creates the database if needed and brings it to the latest migration. */
export async function prepareDatabase(url: string): Promise<void> {
  const name = new URL(url).pathname.slice(1);
  if (!/^ai_study_(test|e2e)$/.test(name)) {
    throw new Error(`Refusing to prepare database "${name}" for tests`);
  }

  const adminUrl = new URL(url);
  adminUrl.pathname = "/postgres";
  const admin = new Client({ connectionString: adminUrl.href });
  await admin.connect();
  const { rowCount } = await admin.query(
    "select 1 from pg_database where datname = $1",
    [name],
  );
  if (!rowCount) await admin.query(`create database ${name}`);
  await admin.end();

  const client = new Client({ connectionString: url });
  await client.connect();
  await migrate(drizzle(client), { migrationsFolder: "drizzle" });
  await client.end();
}
