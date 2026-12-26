import { Client } from "pg";
import { prepareDatabase } from "../support/database";

export default async function globalSetup() {
  const url = process.env.DATABASE_URL ?? "";
  await prepareDatabase(url);

  const client = new Client({ connectionString: url });
  await client.connect();
  await client.query('truncate "user", rate_limit cascade');
  await client.end();
}
