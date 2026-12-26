import { parseArgs } from "node:util";
import { createAccount } from "../src/server/accounts";
import { run } from "./run";

void run(async () => {
  const { values } = parseArgs({
    options: { email: { type: "string" }, name: { type: "string" } },
  });
  if (!values.email || !values.name) {
    throw new Error(
      'Usage: npm run user:create -- --email an@example.com --name "An"',
    );
  }

  const { password } = await createAccount({
    email: values.email,
    name: values.name,
  });
  console.log(`Created ${values.email}. Password (shown once): ${password}`);
});
