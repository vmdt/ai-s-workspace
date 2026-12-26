import { pool } from "../src/server/db";

/** Runs a command, explains a failure in one line and closes the database. */
export async function run(main: () => Promise<void>): Promise<void> {
  try {
    await main();
  } catch (error) {
    const { message, code } = error as { message?: string; code?: string };
    console.error((message || code || String(error)).split("\n")[0]);
    process.exitCode = 1;
  } finally {
    await pool.end();
  }
}
