"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  type FormEvent,
  type ReactNode,
  useEffect,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";
import {
  type AddKeywordProblem,
  addKeyword,
  findTextProblem,
} from "@/lib/add-keyword";
import { signInPath } from "@/lib/return-path";

const noSubscription = () => () => {};

// The problems with the text itself. The others do not make the field invalid.
const textProblems: AddKeywordProblem[] = [
  "empty",
  "too-long",
  "link-too-long",
  "refused",
];

const textButton =
  "min-h-11 flex-none rounded-lg px-3 text-sm font-semibold whitespace-nowrap text-primary disabled:opacity-60";
const primaryButton =
  "min-h-11 rounded-lg bg-primary px-4 text-sm font-semibold text-white disabled:opacity-60";

/** The sidebar button, its dialog and the confirmation of what was added. */
export function AddKeyword() {
  const router = useRouter();
  const pathname = usePathname();
  // False until JavaScript runs, so the button does not look usable before.
  const ready = useSyncExternalStore(
    noSubscription,
    () => true,
    () => false,
  );
  const openerRef = useRef<HTMLButtonElement>(null);
  const dialogRef = useRef<HTMLDialogElement>(null);
  const fieldRef = useRef<HTMLInputElement>(null);
  // Set at once, so a second submit is blocked before React renders again.
  const savingRef = useRef(false);
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState<AddKeywordProblem | null>(null);
  // A new key per submit, so the same error is announced again.
  const [attempt, setAttempt] = useState(0);
  const [added, setAdded] = useState<{ text: string; count: number } | null>(
    null,
  );

  // Chrome lets a second Esc close the dialog when only `cancel` is prevented.
  useEffect(() => {
    function keepOpen(event: KeyboardEvent) {
      if (event.key === "Escape" && savingRef.current) event.preventDefault();
    }
    window.addEventListener("keydown", keepOpen, true);
    return () => window.removeEventListener("keydown", keepOpen, true);
  }, []);

  function open() {
    dialogRef.current?.showModal();
    // showModal() would leave the focus on "Đóng".
    fieldRef.current?.focus();
  }

  function showProblem(found: AddKeywordProblem) {
    setProblem(found);
    // The browser may have closed the dialog during the save.
    if (!dialogRef.current?.open) dialogRef.current?.showModal();
    fieldRef.current?.focus();
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const field = fieldRef.current;
    if (!field || savingRef.current) return;

    const text = field.value;
    setAttempt((count) => count + 1);
    setProblem(null);
    const found = findTextProblem(text);
    if (found) return showProblem(found);

    savingRef.current = true;
    setSaving(true);
    // The pressed button is about to be disabled and would drop the focus.
    field.focus();
    const result = await addKeyword(text);
    savingRef.current = false;
    setSaving(false);
    if ("problem" in result) return showProblem(result.problem);

    // No close event follows if the browser has closed the dialog already.
    field.value = "";
    dialogRef.current?.close();
    setAdded((last) => ({
      text: result.text,
      count: (last?.count ?? 0) + 1,
    }));
    router.refresh();
  }

  function closed() {
    // Closed by the browser in the middle of a save: the text is still needed.
    if (savingRef.current) return;
    if (fieldRef.current) fieldRef.current.value = "";
    setProblem(null);
    openerRef.current?.focus();
  }

  const messages: Record<AddKeywordProblem, ReactNode> = {
    empty: "Nhập keyword hoặc liên kết.",
    "too-long": "Keyword dài tối đa 300 ký tự.",
    "link-too-long": "Liên kết dài tối đa 2.048 ký tự.",
    "signed-out": (
      <>
        Phiên đăng nhập đã hết hạn.{" "}
        {/* A new tab, so that the typed text stays here. */}
        <a
          href={signInPath(pathname)}
          target="_blank"
          rel="noopener"
          className="font-semibold underline underline-offset-2"
        >
          Đăng nhập lại
        </a>{" "}
        rồi thử lại.
      </>
    ),
    refused: "Nội dung này có ký tự không dùng được. Sửa lại rồi thử lại.",
    "not-saved": "Chưa lưu được. Kiểm tra kết nối rồi thử lại.",
  };

  return (
    <>
      <button
        ref={openerRef}
        type="button"
        onClick={open}
        disabled={!ready}
        className={`mb-3 ${primaryButton}`}
      >
        Thêm keyword
      </button>

      <dialog
        ref={dialogRef}
        aria-labelledby="add-keyword-title"
        onCancel={(event) => {
          if (savingRef.current) event.preventDefault();
        }}
        onClose={closed}
        // A press on the backdrop must not take the focus out of the field.
        onMouseDown={(event) => {
          if (event.target === event.currentTarget) event.preventDefault();
        }}
        className="m-auto max-h-[calc(100dvh-32px)] w-[min(480px,calc(100%-32px))] max-w-none overflow-auto rounded-xl bg-white p-6 text-ink shadow-[0_18px_48px] shadow-ink/28 backdrop:bg-ink/48"
      >
        <form noValidate onSubmit={submit} className="flex flex-col gap-4">
          <div className="flex items-center justify-between gap-2.5">
            <h2 id="add-keyword-title" className="text-xl font-bold">
              Thêm keyword
            </h2>
            <button
              type="button"
              onClick={() => dialogRef.current?.close()}
              disabled={saving}
              className={`-mr-3 ${textButton}`}
            >
              Đóng
            </button>
          </div>
          <div className="flex flex-col gap-1.5">
            <label htmlFor="add-keyword-text" className="text-sm font-semibold">
              Keyword hoặc liên kết
            </label>
            <input
              ref={fieldRef}
              id="add-keyword-text"
              type="text"
              autoComplete="off"
              readOnly={saving}
              aria-invalid={
                problem && textProblems.includes(problem) ? true : undefined
              }
              aria-describedby={problem ? "add-keyword-error" : undefined}
              className="min-h-[46px] w-full rounded-lg border border-field bg-white px-3.5 text-[15px] aria-invalid:border-danger"
            />
            {problem && (
              <p
                key={attempt}
                id="add-keyword-error"
                role="alert"
                className="text-sm text-danger"
              >
                {messages[problem]}
              </p>
            )}
          </div>
          <button
            type="submit"
            disabled={saving}
            className={`self-end ${primaryButton}`}
          >
            {saving ? "Đang thêm…" : "Thêm"}
          </button>
        </form>
      </dialog>

      {/* Always in the page: screen readers announce changes of its content. */}
      <div
        role="status"
        className="fixed right-4 bottom-4 left-4 md:right-6 md:bottom-6 md:left-auto md:max-w-105"
      >
        {added && (
          <div
            key={added.count}
            className="rounded-xl border border-line bg-white py-1 pr-1 pl-4 text-sm shadow-[0_8px_24px] shadow-ink/16"
          >
            <div className="flex items-center justify-between gap-2">
              {/* Only the keyword shrinks, so the closing mark always stays. */}
              <p className="flex min-w-0 whitespace-pre">
                <span className="flex-none">Đã thêm “</span>
                <span className="min-w-0 overflow-hidden text-ellipsis">
                  {added.text}
                </span>
                <span className="flex-none">”.</span>
              </p>
              <button
                type="button"
                onClick={() => {
                  setAdded(null);
                  openerRef.current?.focus();
                }}
                className={textButton}
              >
                Đóng
              </button>
            </div>
            {pathname !== "/library" && (
              <Link
                href="/library"
                className="flex min-h-11 w-fit items-center rounded-lg font-semibold whitespace-nowrap text-primary"
              >
                Xem trong thư viện
              </Link>
            )}
          </div>
        )}
      </div>
    </>
  );
}
