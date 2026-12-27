"use client";

import Link from "next/link";
import { type FormEvent, type RefObject, useRef, useState } from "react";
import { flushSync } from "react-dom";
import {
  dangerButton,
  field,
  moveFocus,
  onEscape,
  outlineButton,
  primaryButton,
  textButton,
  useChange,
  useReady,
} from "@/components/label-controls";
import { LabelError } from "@/components/label-error";
import {
  createLabel,
  deleteLabel,
  type LabelKind,
  type LabelProblem,
  renameLabel,
} from "@/lib/label-requests";
import type { CountedLabel } from "@/lib/labels";

const copy = {
  category: {
    title: "Category",
    field: "Tên category mới",
    create: "Tạo category",
    remove: "Xóa category",
    none: "Chưa có category nào.",
  },
  tag: {
    title: "Tag",
    field: "Tag mới",
    create: "Tạo tag",
    remove: "Xóa tag",
    none: "Chưa có tag nào.",
  },
};

function confirmText(kind: LabelKind, used: number) {
  if (kind === "category") {
    return used
      ? `${used} keyword sẽ chuyển sang Chưa phân loại, không bị xóa.`
      : "Category này chưa có keyword nào.";
  }
  return used
    ? `Tag sẽ được gỡ khỏi ${used} keyword. Keyword không bị xóa.`
    : "Tag này chưa gắn với keyword nào.";
}

// The problems with the text itself. The others do not make the field invalid.
const nameProblems: LabelProblem[] = [
  "empty",
  "too-long",
  "duplicate",
  "refused",
];

const invalid = (problem: LabelProblem | null) =>
  problem && nameProblems.includes(problem) ? true : undefined;

const itemRow = "flex flex-col gap-2 py-1.5 pr-2 pl-4";
const itemLine =
  "grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 xl:grid-cols-[minmax(0,1fr)_auto_128px]";
const itemName =
  "flex min-h-11 min-w-0 items-center text-[15px] leading-[22px]";
const itemCount =
  "row-start-2 pb-1.5 text-sm whitespace-nowrap text-muted xl:col-start-2 xl:row-start-1 xl:pb-0";

/** Which deletions are waiting for confirmation, across both lists. */
function useConfirmations() {
  const [open, setOpen] = useState<string[]>([]);
  const deletingRef = useRef(new Set<string>());

  return {
    isOpen: (id: string) => open.includes(id),
    // A row that is being deleted keeps its confirmation.
    open: (id: string) =>
      setOpen((ids) => [
        ...ids.filter((other) => deletingRef.current.has(other)),
        id,
      ]),
    close: (id: string) =>
      setOpen((ids) => ids.filter((other) => other !== id)),
    setDeleting: (id: string, deleting: boolean) => {
      if (deleting) deletingRef.current.add(id);
      else deletingRef.current.delete(id);
    },
  };
}

type Confirmations = ReturnType<typeof useConfirmations>;

export function LabelLists({
  categories,
  uncategorizedCount,
  tags,
}: {
  categories: CountedLabel[];
  uncategorizedCount: number;
  tags: CountedLabel[];
}) {
  const confirmations = useConfirmations();

  return (
    <div className="grid grid-cols-1 gap-8 lg:grid-cols-2 lg:items-start lg:gap-6">
      <LabelList
        kind="category"
        items={categories}
        uncategorizedCount={uncategorizedCount}
        confirmations={confirmations}
      />
      <LabelList kind="tag" items={tags} confirmations={confirmations} />
    </div>
  );
}

function LabelList({
  kind,
  items,
  uncategorizedCount,
  confirmations,
}: {
  kind: LabelKind;
  items: CountedLabel[];
  /** Only the categories have a row for keywords without one. */
  uncategorizedCount?: number;
  confirmations: Confirmations;
}) {
  const headingRef = useRef<HTMLHeadingElement>(null);

  return (
    <section
      aria-labelledby={`heading-${kind}`}
      className="flex min-w-0 flex-col gap-4"
    >
      <h2
        ref={headingRef}
        id={`heading-${kind}`}
        tabIndex={-1}
        className="w-fit rounded text-lg leading-[26px] font-bold"
      >
        {copy[kind].title}
      </h2>
      <CreateForm kind={kind} />
      <ul className="divide-y divide-line rounded-xl border border-line bg-white">
        {items.length === 0 && (
          <li className="p-4 text-[15px] leading-[22px] text-muted">
            {copy[kind].none}
          </li>
        )}
        {items.map((item) => (
          <LabelRow
            key={item.id}
            kind={kind}
            item={item}
            headingRef={headingRef}
            confirmations={confirmations}
          />
        ))}
        {kind === "category" && (
          <li className={itemRow}>
            <div className={itemLine}>
              <span className={`${itemName} font-medium`}>Chưa phân loại</span>
              <span className={itemCount}>{uncategorizedCount} keyword</span>
            </div>
          </li>
        )}
      </ul>
      {kind === "tag" && (
        <p className="text-sm text-muted">
          Mỗi keyword có một category chính và nhiều tag.
        </p>
      )}
    </section>
  );
}

function CreateForm({ kind }: { kind: LabelKind }) {
  const ready = useReady();
  const change = useChange();
  const fieldRef = useRef<HTMLInputElement>(null);
  const fieldId = `new-${kind}`;
  const errorId = `${fieldId}-error`;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const input = fieldRef.current;
    if (!input || change.busyRef.current) return;

    // The pressed button is about to be disabled and would drop the focus.
    input.focus();
    if (await change.send(() => createLabel(kind, input.value))) {
      return moveFocus(input, input);
    }
    await change.refresh();
    input.value = "";
    moveFocus(input, input);
  }

  return (
    <form
      noValidate
      onSubmit={submit}
      className="flex min-w-0 flex-col gap-1.5"
    >
      <label htmlFor={fieldId} className="text-sm font-semibold">
        {copy[kind].field}
      </label>
      <div className="flex flex-wrap gap-2">
        <input
          ref={fieldRef}
          id={fieldId}
          type="text"
          autoComplete="off"
          readOnly={change.busy}
          aria-invalid={invalid(change.problem)}
          aria-describedby={change.problem ? errorId : undefined}
          className={field}
        />
        <button
          type="submit"
          disabled={!ready || change.busy}
          className={primaryButton}
        >
          {copy[kind].create}
        </button>
      </div>
      {change.problem && (
        <LabelError
          id={errorId}
          kind={kind}
          problem={change.problem}
          attempt={change.attempt}
        />
      )}
    </form>
  );
}

function LabelRow({
  kind,
  item,
  headingRef,
  confirmations,
}: {
  kind: LabelKind;
  item: CountedLabel;
  headingRef: RefObject<HTMLHeadingElement | null>;
  confirmations: Confirmations;
}) {
  const ready = useReady();
  const rename = useChange();
  const removal = useChange();
  const [renaming, setRenaming] = useState(false);
  const fieldRef = useRef<HTMLInputElement>(null);
  const renameRef = useRef<HTMLButtonElement>(null);
  const deleteRef = useRef<HTMLButtonElement>(null);
  const confirmRef = useRef<HTMLDivElement>(null);
  const keepRef = useRef<HTMLButtonElement>(null);
  const removeRef = useRef<HTMLButtonElement>(null);

  const open = confirmations.isOpen(item.id);
  const nameId = `name-${item.id}`;
  const errorId = `error-${item.id}`;
  const confirmId = `confirm-${item.id}`;

  function startRename() {
    confirmations.close(item.id);
    flushSync(() => {
      rename.reset();
      setRenaming(true);
    });
    fieldRef.current?.focus();
    fieldRef.current?.select();
  }

  function cancelRename() {
    if (rename.busyRef.current) return;
    flushSync(() => setRenaming(false));
    renameRef.current?.focus();
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const input = fieldRef.current;
    if (!input || rename.busyRef.current) return;

    input.focus();
    if (await rename.send(() => renameLabel(kind, item.id, input.value))) {
      return moveFocus(input, input);
    }
    await rename.refresh();
    // Read before the form goes, taking the focus with it.
    const active = document.activeElement;
    flushSync(() => setRenaming(false));
    if (active === input || active === document.body) {
      renameRef.current?.focus();
    }
  }

  function openConfirmation() {
    flushSync(() => {
      removal.reset();
      confirmations.open(item.id);
    });
    keepRef.current?.focus();
  }

  function closeConfirmation() {
    if (removal.busyRef.current) return;
    confirmations.close(item.id);
    deleteRef.current?.focus();
  }

  async function remove() {
    const box = confirmRef.current;
    if (!box || removal.busyRef.current) return;

    box.focus();
    confirmations.setDeleting(item.id, true);
    if (await removal.send(() => deleteLabel(kind, item.id))) {
      confirmations.setDeleting(item.id, false);
      return moveFocus(box, removeRef.current);
    }
    // Before the reload, which takes this row away.
    moveFocus(box, headingRef.current);
    await removal.refresh();
  }

  if (renaming) {
    return (
      <li className={itemRow}>
        <form
          noValidate
          aria-label={`Đổi tên ${item.name}`}
          onSubmit={save}
          onKeyDown={(event) => onEscape(event, cancelRename)}
          className="flex min-w-0 flex-col gap-1.5 py-1 pr-2"
        >
          <div className="flex flex-wrap gap-2">
            <input
              ref={fieldRef}
              type="text"
              autoComplete="off"
              defaultValue={item.name}
              readOnly={rename.busy}
              aria-label={`Đổi tên ${item.name}`}
              aria-invalid={invalid(rename.problem)}
              aria-describedby={rename.problem ? errorId : undefined}
              className={field}
            />
            <div className="flex flex-none gap-2">
              <button
                type="submit"
                disabled={rename.busy}
                className={primaryButton}
              >
                Lưu
              </button>
              <button
                type="button"
                onClick={cancelRename}
                disabled={rename.busy}
                className={outlineButton}
              >
                Hủy
              </button>
            </div>
          </div>
          {rename.problem && (
            <LabelError
              id={errorId}
              kind={kind}
              problem={rename.problem}
              attempt={rename.attempt}
            />
          )}
        </form>
      </li>
    );
  }

  return (
    <li className={itemRow}>
      <div className={itemLine}>
        {kind === "category" ? (
          <Link
            id={nameId}
            href={`/categories/${item.id}`}
            className={`${itemName} font-bold hover:text-primary`}
          >
            <span className="min-w-0 wrap-anywhere">{item.name}</span>
          </Link>
        ) : (
          <span id={nameId} className={`${itemName} font-bold`}>
            <span className="min-w-0 wrap-anywhere">{item.name}</span>
          </span>
        )}
        <span className={itemCount}>{item.keywordCount} keyword</span>
        <div className="col-start-2 row-start-1 row-end-3 flex xl:col-start-3 xl:row-end-2 xl:justify-end">
          <button
            ref={renameRef}
            type="button"
            onClick={startRename}
            disabled={!ready || removal.busy}
            aria-describedby={nameId}
            className={`${textButton} text-primary`}
          >
            Đổi tên
          </button>
          <button
            ref={deleteRef}
            type="button"
            onClick={open ? closeConfirmation : openConfirmation}
            disabled={!ready || removal.busy}
            aria-describedby={nameId}
            aria-expanded={open}
            className={`${textButton} text-danger`}
          >
            Xóa
          </button>
        </div>
      </div>
      {open && (
        <div
          ref={confirmRef}
          role="group"
          aria-labelledby={confirmId}
          tabIndex={-1}
          onKeyDown={(event) => onEscape(event, closeConfirmation)}
          className="mr-2 mb-2 flex flex-wrap items-center justify-between gap-x-4 gap-y-2.5 rounded-lg bg-notice p-3 text-notice-ink"
        >
          <p id={confirmId} className="flex-[1_1_200px] text-sm">
            {confirmText(kind, item.keywordCount)}
          </p>
          <div className="flex flex-none gap-2">
            <button
              ref={keepRef}
              type="button"
              onClick={closeConfirmation}
              disabled={removal.busy}
              className={outlineButton}
            >
              Hủy
            </button>
            <button
              ref={removeRef}
              type="button"
              onClick={remove}
              disabled={removal.busy}
              aria-describedby={removal.problem ? errorId : undefined}
              className={dangerButton}
            >
              {copy[kind].remove}
            </button>
          </div>
        </div>
      )}
      {open && removal.problem && (
        <LabelError
          id={errorId}
          kind={kind}
          problem={removal.problem}
          attempt={removal.attempt}
          className="mr-2 mb-2"
        />
      )}
    </li>
  );
}
