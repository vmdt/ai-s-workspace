import { api } from "./api/browser";
import { isLink } from "./is-link";

export type AddKeywordProblem =
  | "empty"
  | "too-long"
  | "link-too-long"
  | "signed-out"
  | "refused"
  | "not-saved";

const maxKeywordLength = 300;
const maxLinkLength = 2048;

/** The problems that can be found before sending anything. */
export function findTextProblem(
  text: string,
): "empty" | "too-long" | "link-too-long" | null {
  const trimmed = text.trim();
  if (!trimmed) return "empty";

  const link = isLink(trimmed);
  // Code points, so a character outside the basic plane counts once.
  const length = [...trimmed].length;
  if (length <= (link ? maxLinkLength : maxKeywordLength)) return null;
  return link ? "link-too-long" : "too-long";
}

/** Saves a keyword or a link from the browser. It never throws. */
export async function addKeyword(
  text: string,
): Promise<{ text: string } | { problem: AddKeywordProblem }> {
  const problem = findTextProblem(text);
  if (problem) return { problem };

  try {
    const { data, error, response } = await api.POST("/api/keywords", {
      body: { text },
      signal: AbortSignal.timeout(10_000),
    });
    // A Wi-Fi sign-in page may answer with HTML, so check what arrived.
    if (response.status === 201 && typeof data?.text === "string") {
      return { text: data.text };
    }
    if (response.status === 401) return { problem: "signed-out" };
    // While the backend is down the body is plain text, without these fields.
    if (error?.error?.code === "INVALID_INPUT") return { problem: "refused" };
  } catch {
    // A network error, a timeout or a body that is not JSON.
  }
  return { problem: "not-saved" };
}
