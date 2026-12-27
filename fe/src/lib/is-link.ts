/**
 * Whether a text is a web address. It is the only gate for using a learner's
 * text as an href, so nothing but http and https may pass.
 */
export function isLink(text: string): boolean {
  return /^https?:\/\/\S+$/i.test(text.trim());
}
