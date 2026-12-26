import { parseArgs } from "node:util";
import { resetPassword } from "../src/server/accounts";
import { run } from "./run";

void run(async () => {
  const { values } = parseArgs({ options: { email: { type: "string" } } });
  if (!values.email) {
    throw new Error(
      "Usage: npm run user:reset-password -- --email an@example.com",
    );
  }

  const { password } = await resetPassword(values.email);
  console.log(
    `Reset ${values.email} and ended its sessions. New password (shown once): ${password}`,
  );
});
