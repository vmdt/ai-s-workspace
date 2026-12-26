import { pool } from "../src/server/db";

/** Runs a command, explains a failure in one line and closes the database. */
export async function run(main: () => Promise<void>): Promise<void> {
  try {
    await main();
  } catch (error) {
    console.error(explain(error));
    process.exitCode = 1;
  } finally {
    await pool.end();
  }
}

function explain(error: unknown): string {
  if (!(error instanceof Error)) return String(error);

  // Drizzle reports the failed query and keeps the real reason in the cause.
  let reason: Error & { code?: string } = error;
  while (reason.cause instanceof Error) reason = reason.cause;

  const [line] = (reason.message || reason.code || reason.name).split("\n");
  return reason === error ? line : `Database error: ${line}`;
}
