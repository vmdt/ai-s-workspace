import { betterAuth } from "better-auth";
import { drizzleAdapter } from "better-auth/adapters/drizzle";
import { db } from "./db";
import * as schema from "./db/schema";
import { env } from "./env";

const day = 60 * 60 * 24;

export const auth = betterAuth({
  baseURL: env.BETTER_AUTH_URL,
  secret: env.BETTER_AUTH_SECRET,
  database: drizzleAdapter(db, { provider: "pg", schema }),
  emailAndPassword: {
    enabled: true,
    disableSignUp: true,
    minPasswordLength: 12,
  },
  session: {
    expiresIn: 7 * day,
    updateAge: day,
    // Read the database every time, so a revoked session stops at once.
    cookieCache: { enabled: false },
  },
  // Applies to HTTP requests only, not to direct auth.api calls.
  rateLimit: {
    enabled: true,
    storage: "database",
    customRules: { "/sign-in/email": { window: 60, max: 5 } },
  },
  advanced: { ipAddress: { ipAddressHeaders: ["x-real-ip"] } },
});
