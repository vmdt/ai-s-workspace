export type Env = { API_URL: string };

export function parseEnv(source: Record<string, string | undefined>): Env {
  const url = URL.parse(source.API_URL ?? "");
  // The href of a bare address is its origin and a slash, so this comparison
  // rejects credentials, a path, a query and a hash.
  if (
    !url ||
    !["http:", "https:"].includes(url.protocol) ||
    url.href !== `${url.origin}/`
  ) {
    // The name only: the value may contain credentials.
    throw new Error("Missing or invalid environment variables: API_URL");
  }
  return { API_URL: url.origin };
}

/** Reads the address when called, so that a build does not need it. */
export function apiUrl(): string {
  return parseEnv(process.env).API_URL;
}

export function checkEnv() {
  try {
    parseEnv(process.env);
  } catch (error) {
    // Next.js logs an error thrown at startup but keeps listening and answers 500.
    console.error(error instanceof Error ? error.message : error);
    process.exit(1);
  }
}
