import { afterEach, beforeEach, expect, onTestFinished, test, vi } from "vitest";
import { watchProgress } from "@/lib/watch-progress";

/** The request, stubbed below the real client. */
const backend = vi.hoisted(() => ({
  fetch: vi.fn<(request: Request) => Promise<Response>>(),
}));

vi.mock("@/lib/api/browser", async () => {
  const { default: createClient } = await import("openapi-fetch");
  return {
    api: createClient({
      baseUrl: "http://backend.test",
      fetch: (request: Request) => backend.fetch(request),
    }),
  };
});

const reply = (status: number, body: string) =>
  new Response(body, {
    status,
    headers: { "content-type": "application/json" },
  });
const json = (status: number, body: unknown) =>
  reply(status, JSON.stringify(body));

const item = (
  keyword_id: string,
  state: string,
  step: string | null = null,
) => ({
  keyword_id,
  keyword_text: keyword_id,
  state,
  step,
  error_code: null,
});

const pending = { a: "processing:searching", b: "queued:" };
const a = item("a", "processing", "searching");
const b = item("b", "queued");
const same = () => json(200, { items: [a, b] });
const changed = () =>
  json(200, { items: [item("a", "processing", "writing"), b] });

/** The page, as far as `watchProgress` uses it. */
let page: EventTarget & { hidden: boolean };

function setHidden(hidden: boolean) {
  page.hidden = hidden;
  page.dispatchEvent(new Event("visibilitychange"));
}

const pass = (ms: number) => vi.advanceTimersByTimeAsync(ms);
const asked = () => backend.fetch.mock.calls.length;

/** Keeps the next question open until the returned function answers it. */
function hold() {
  let give: (response: Response) => void = () => {};
  backend.fetch.mockImplementationOnce(
    () =>
      new Promise((resolve) => {
        give = resolve;
      }),
  );
  return async (response: Response) => {
    give(response);
    await pass(0);
  };
}

function start() {
  const onChange = vi.fn();
  return { onChange, stop: watchProgress(pending, onChange) };
}

beforeEach(() => {
  vi.useFakeTimers();
  page = Object.assign(new EventTarget(), { hidden: false });
  vi.stubGlobal("document", page);
  backend.fetch.mockReset();
  backend.fetch.mockImplementation(async () => same());
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

test("asks after 3 s, then 3 s after each answer", async () => {
  const timeout = vi.spyOn(AbortSignal, "timeout");
  onTestFinished(() => timeout.mockRestore());
  const { onChange } = start();

  await pass(2999);
  expect(asked()).toBe(0);
  await pass(1);
  expect(asked()).toBe(1);
  await pass(2999);
  expect(asked()).toBe(1);
  await pass(1);
  expect(asked()).toBe(2);

  const [[request]] = backend.fetch.mock.calls;
  expect(request.method).toBe("GET");
  expect(request.url).toBe("http://backend.test/api/enrichment-status");
  expect(request.cache).toBe("no-store");
  expect(timeout).toHaveBeenCalledWith(10_000);
  expect(onChange).not.toHaveBeenCalled();
});

test("counts the 3 s from a slow answer, not from the question", async () => {
  const answer = hold();
  start();
  await pass(3000);
  await pass(2000);
  await answer(same());

  await pass(2999);
  expect(asked()).toBe(1);
  await pass(1);
  expect(asked()).toBe(2);
});

test("never asks twice at once", async () => {
  hold();
  start();
  await pass(60_000);
  setHidden(true);
  setHidden(false);
  await pass(60_000);
  expect(asked()).toBe(1);
});

test.each([
  ["a state", [a, item("b", "processing", "searching")]],
  ["a step", [item("a", "processing", "writing"), b]],
  ["the end of a run", [item("a", "succeeded"), b]],
  ["the presence of a pending keyword", [b]],
])("reports a change of %s once, then is silent", async (_, items) => {
  backend.fetch.mockImplementation(async () => json(200, { items }));
  const { onChange } = start();

  await pass(3000);
  expect(onChange).toHaveBeenCalledTimes(1);

  await pass(30_000);
  setHidden(true);
  setHidden(false);
  await pass(30_000);
  expect(asked()).toBe(1);
  expect(onChange).toHaveBeenCalledTimes(1);
});

test("ignores keywords that are not pending", async () => {
  const others = [item("c", "processing", "writing"), item("d", "succeeded")];
  backend.fetch.mockImplementation(async () =>
    json(200, { items: [...others, b, a] }),
  );
  const { onChange } = start();

  await pass(6000);
  expect(asked()).toBe(2);
  expect(onChange).not.toHaveBeenCalled();
});

test.each<[string, () => Promise<Response>]>([
  ["a network error", () => Promise.reject(new TypeError("Failed to fetch"))],
  ["a 500", async () => json(500, { items: [] })],
  ["an unreadable body", async () => reply(200, "<!doctype html>")],
  ["a body without items", async () => json(200, {})],
])("ignores %s and asks again after 3 s", async (_, fail) => {
  backend.fetch.mockImplementationOnce(fail);
  const { onChange } = start();

  await pass(3000);
  expect(asked()).toBe(1);
  expect(onChange).not.toHaveBeenCalled();

  backend.fetch.mockImplementationOnce(async () => changed());
  await pass(2999);
  expect(asked()).toBe(1);
  await pass(1);
  expect(asked()).toBe(2);
  expect(onChange).toHaveBeenCalledTimes(1);
});

test("gives up on a question after its timeout and asks again", async () => {
  const controller = new AbortController();
  const timeout = vi
    .spyOn(AbortSignal, "timeout")
    .mockReturnValueOnce(controller.signal);
  onTestFinished(() => timeout.mockRestore());
  backend.fetch.mockImplementationOnce(
    ({ signal }) =>
      new Promise((_, reject) => {
        signal.addEventListener("abort", () => reject(signal.reason));
      }),
  );
  const { onChange } = start();

  await pass(10_000);
  expect(asked()).toBe(1);
  controller.abort(new DOMException("Too slow", "TimeoutError"));
  await pass(3000);
  expect(asked()).toBe(2);
  expect(onChange).not.toHaveBeenCalled();
});

test("ends at a 401 without a report", async () => {
  backend.fetch.mockImplementation(async () => json(401, {}));
  const { onChange } = start();

  await pass(30_000);
  setHidden(true);
  setHidden(false);
  await pass(30_000);
  expect(asked()).toBe(1);
  expect(onChange).not.toHaveBeenCalled();
});

test("asks nothing while hidden, then at once and only once", async () => {
  start();
  await pass(1000);
  setHidden(true);
  expect(vi.getTimerCount()).toBe(0);
  await pass(60_000);
  expect(asked()).toBe(0);

  const answer = hold();
  setHidden(false);
  await pass(0);
  expect(asked()).toBe(1);
  setHidden(false);
  await pass(0);
  expect(asked()).toBe(1);

  await answer(same());
  await pass(3000);
  expect(asked()).toBe(2);
});

test("keeps one timer when it becomes visible before the next question", async () => {
  start();
  await pass(1000);
  setHidden(false);
  await pass(0);
  expect(asked()).toBe(1);
  await pass(3000);
  expect(asked()).toBe(2);
});

test("asks nothing when started on a hidden page", async () => {
  page.hidden = true;
  start();
  await pass(60_000);
  expect(asked()).toBe(0);

  setHidden(false);
  await pass(0);
  expect(asked()).toBe(1);
});

test("reports an answer that arrives while hidden", async () => {
  const answer = hold();
  const { onChange } = start();
  await pass(3000);
  setHidden(true);

  await answer(changed());
  expect(onChange).toHaveBeenCalledTimes(1);
});

test("keeps no timer after an unchanged answer while hidden", async () => {
  const answer = hold();
  start();
  await pass(3000);
  setHidden(true);

  await answer(same());
  expect(vi.getTimerCount()).toBe(0);
  await pass(60_000);
  expect(asked()).toBe(1);
});

test("asks nothing after it is stopped", async () => {
  const { stop } = start();
  stop();
  await pass(60_000);
  setHidden(true);
  setHidden(false);
  await pass(60_000);
  expect(asked()).toBe(0);
});

test("reports nothing when an answer arrives after stopping", async () => {
  const answer = hold();
  const { onChange, stop } = start();
  await pass(3000);
  stop();

  await answer(changed());
  await pass(60_000);
  expect(onChange).not.toHaveBeenCalled();
  expect(asked()).toBe(1);
});
