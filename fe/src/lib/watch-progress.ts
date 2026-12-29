import { api } from "@/lib/api/browser";
import { pendingRuns } from "@/lib/enrichment";

const delayMs = 3000;

/**
 * Asks for progress until a run in `pending` has changed, then calls `onChange`
 * once. Returns a function that stops it.
 */
export function watchProgress(
  pending: Record<string, string>,
  onChange: () => void,
): () => void {
  let timer: ReturnType<typeof setTimeout> | undefined;
  let asking = false;
  let stopped = false;

  function schedule() {
    clearTimeout(timer);
    if (!document.hidden) timer = setTimeout(ask, delayMs);
  }

  function stop() {
    stopped = true;
    clearTimeout(timer);
    document.removeEventListener("visibilitychange", visibilityChanged);
  }

  function visibilityChanged() {
    if (document.hidden) clearTimeout(timer);
    else if (!asking) ask();
  }

  async function ask() {
    clearTimeout(timer);
    asking = true;
    let changed = false;
    try {
      const { data, response } = await api.GET("/api/enrichment-status", {
        signal: AbortSignal.timeout(10_000),
        cache: "no-store",
      });
      if (stopped) return;
      if (response.status === 401) return stop();
      if (response.status === 200 && data) {
        const now = pendingRuns(
          data.items.map(({ keyword_id, ...enrichment }) => ({
            keywordId: keyword_id,
            enrichment,
          })),
        );
        changed = Object.entries(pending).some(([id, run]) => now[id] !== run);
      }
    } catch {
      // A network error, a timeout or a body that cannot be read.
    }
    asking = false;
    if (stopped) return;
    if (!changed) return schedule();
    stop();
    onChange();
  }

  document.addEventListener("visibilitychange", visibilityChanged);
  schedule();
  return stop;
}
