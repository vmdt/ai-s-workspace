export async function register() {
  if (process.env.NEXT_RUNTIME === "nodejs") {
    const { checkEnv } = await import("./server/check-env");
    await checkEnv();
  }
}
