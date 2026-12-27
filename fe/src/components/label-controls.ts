"use client";

import { useRouter } from "next/navigation";
import {
  type KeyboardEvent,
  useEffect,
  useRef,
  useState,
  useSyncExternalStore,
  useTransition,
} from "react";
import { flushSync } from "react-dom";
import type { LabelProblem } from "@/lib/label-requests";

const noSubscription = () => () => {};

/** False until JavaScript runs, so the buttons do not look usable before. */
export function useReady() {
  return useSyncExternalStore(
    noSubscription,
    () => true,
    () => false,
  );
}

export const button =
  "min-h-11 flex-none rounded-lg text-sm font-semibold whitespace-nowrap disabled:opacity-60";
export const primaryButton = `${button} bg-primary px-4 text-white`;
export const dangerButton = `${button} bg-danger px-4 text-white`;
export const outlineButton = `${button} border border-field bg-white px-4 text-ink`;
export const textButton = `${button} min-w-11 px-2`;
export const field =
  "min-h-[46px] max-w-full min-w-0 flex-[1_1_180px] rounded-lg border border-field bg-white px-3.5 text-[15px] aria-invalid:border-danger";

/** Moves the focus, unless the learner has moved it away from `held`. */
export function moveFocus(held: HTMLElement, to: HTMLElement | null) {
  const active = document.activeElement;
  // A control that was disabled or moved may have dropped it to the body.
  if (active === held || active === document.body) to?.focus();
}

// Vietnamese input methods use Escape too; that press belongs to them. Safari
// ends the composition before this event, so only keyCode 229 shows it there.
export function onEscape(event: KeyboardEvent, action: () => void) {
  const { isComposing, keyCode } = event.nativeEvent;
  if (event.key !== "Escape" || isComposing || keyCode === 229) return;
  event.preventDefault();
  action();
}

/** One change to a label, then the reload of the page's data that shows it. */
export function useChange() {
  const router = useRouter();
  // Set at once, so a second submit is blocked before React renders again.
  const busyRef = useRef(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<LabelProblem | null>(null);
  // A new key per request, so the same error is announced again.
  const [attempt, setAttempt] = useState(0);
  const [refreshing, startRefresh] = useTransition();
  const refreshedRef = useRef<(() => void) | null>(null);

  useEffect(() => {
    if (!refreshing) refreshedRef.current?.();
  }, [refreshing]);

  function release() {
    busyRef.current = false;
    setBusy(false);
  }

  return {
    busy,
    busyRef,
    problem,
    attempt,
    reset: () => setProblem(null),
    /** Call only while not busy. A failure is on screen when this returns. */
    async send(request: () => Promise<LabelProblem | null>) {
      busyRef.current = true;
      setBusy(true);
      setProblem(null);
      setAttempt((count) => count + 1);
      const found = await request();
      if (found) {
        // The pressed button must be enabled again before it can be focused.
        flushSync(() => {
          release();
          setProblem(found);
        });
      }
      return found;
    },
    /** Stays busy until the new data is on screen. */
    async refresh() {
      await new Promise<void>((resolve) => {
        refreshedRef.current = resolve;
        startRefresh(() => router.refresh());
      });
      refreshedRef.current = null;
      flushSync(release);
    },
  };
}
