import { z } from "zod";

const envSchema = z.object({
  DATABASE_URL: z.url({ protocol: /^postgres(ql)?$/ }),
  BETTER_AUTH_SECRET: z.string().min(32),
  BETTER_AUTH_URL: z.url({ protocol: /^https?$/ }),
});

export type Env = z.infer<typeof envSchema>;

export function parseEnv(source: Record<string, string | undefined>): Env {
  const result = envSchema.safeParse(source);
  if (result.success) return result.data;

  // Names only: the values may be secrets.
  const names = [...new Set(result.error.issues.map((issue) => issue.path[0]))];
  throw new Error(
    `Missing or invalid environment variables: ${names.join(", ")}`,
  );
}

export const env = parseEnv(process.env);
