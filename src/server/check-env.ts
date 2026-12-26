export async function checkEnv() {
  try {
    await import("./env");
  } catch (error) {
    // Next.js logs an error thrown at startup but keeps listening and answers 500.
    console.error(error instanceof Error ? error.message : error);
    process.exit(1);
  }
}
