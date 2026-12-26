const fallback = "/library";
const internal = "http://internal.invalid";

/** Returns the path to open after sign-in; anything unsafe becomes /library. */
export function safeReturnPath(value: unknown): string {
  if (typeof value !== "string" || !value.startsWith("/")) return fallback;
  // Browsers treat a backslash as a slash and ignore tabs and line breaks.
  if (/[\\\u0000-\u001f]/.test(value)) return fallback;

  const url = URL.parse(value, internal);
  if (!url || url.origin !== internal) return fallback;

  // Check the normalized path: "/..//evil.com" becomes "//evil.com".
  if (url.pathname.startsWith("//")) return fallback;
  if (/^\/(sign-in|api)(\/|$)/.test(url.pathname)) return fallback;

  return url.pathname + url.search + url.hash;
}

export function signInPath(returnTo: string): string {
  return `/sign-in?next=${encodeURIComponent(returnTo)}`;
}
