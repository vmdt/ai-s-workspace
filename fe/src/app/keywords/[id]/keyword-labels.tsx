"use client";

import Link from "next/link";
import { type FormEvent, type RefObject, useRef, useState } from "react";
import { flushSync } from "react-dom";
import {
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
import { addTag, removeTag, setCategory } from "@/lib/label-requests";
import type { Label } from "@/lib/labels";

const panel =
  "flex w-full max-w-[640px] min-w-0 flex-col gap-2.5 rounded-xl border border-line bg-white p-4";
const heading = "w-fit rounded text-lg leading-[26px] font-bold";
const valueName =
  "flex min-h-11 min-w-0 items-center text-[15px] leading-[22px]";
const select = `${field} px-2.5! text-ellipsis`;

export function KeywordLabels({
  keywordId,
  category,
  tags,
  allCategories,
  allTags,
}: {
  keywordId: string;
  category: Label | null;
  tags: Label[];
  allCategories: Label[];
  allTags: Label[];
}) {
  return (
    <>
      <CategorySection
        keywordId={keywordId}
        category={category}
        allCategories={allCategories}
      />
      <TagSection keywordId={keywordId} tags={tags} allTags={allTags} />
    </>
  );
}

function CategorySection({
  keywordId,
  category,
  allCategories,
}: {
  keywordId: string;
  category: Label | null;
  allCategories: Label[];
}) {
  const ready = useReady();
  const change = useChange();
  const [editing, setEditing] = useState(false);
  // The empty value stands for no category.
  const [choice, setChoice] = useState("");
  const selectRef = useRef<HTMLSelectElement>(null);
  const changeRef = useRef<HTMLButtonElement>(null);

  function startChoice() {
    flushSync(() => {
      change.reset();
      setChoice(category?.id ?? "");
      setEditing(true);
    });
    selectRef.current?.focus();
  }

  function cancel() {
    if (change.busyRef.current) return;
    flushSync(() => setEditing(false));
    changeRef.current?.focus();
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const held = selectRef.current;
    if (!held || change.busyRef.current) return;

    // The pressed button is about to be disabled and would drop the focus.
    held.focus();
    // Sent even when nothing differs: no category is a choice too.
    if (await change.send(() => setCategory(keywordId, choice || null))) {
      return moveFocus(held, held);
    }
    await change.refresh();
    // Read before the form goes, taking the focus with it.
    const active = document.activeElement;
    flushSync(() => setEditing(false));
    if (active === held || active === document.body) {
      changeRef.current?.focus();
    }
  }

  return (
    <section aria-labelledby="keyword-category" className={panel}>
      <h2 id="keyword-category" className={heading}>
        Category
      </h2>
      {editing ? (
        <form
          noValidate
          onSubmit={save}
          onKeyDown={(event) => onEscape(event, cancel)}
          className="flex min-w-0 flex-col gap-1.5"
        >
          <div className="flex flex-wrap gap-2">
            <select
              ref={selectRef}
              value={choice}
              // Stays enabled while saving, so that it can hold the focus.
              onChange={(event) => {
                if (!change.busyRef.current) setChoice(event.target.value);
              }}
              aria-labelledby="keyword-category"
              aria-describedby={change.problem ? "category-error" : undefined}
              className={select}
            >
              {allCategories.map(({ id, name }) => (
                <option key={id} value={id}>
                  {name}
                </option>
              ))}
              <option value="">Chưa phân loại</option>
            </select>
            <div className="flex flex-none gap-2">
              <button
                type="submit"
                disabled={change.busy}
                className={primaryButton}
              >
                Lưu
              </button>
              <button
                type="button"
                onClick={cancel}
                disabled={change.busy}
                className={outlineButton}
              >
                Hủy
              </button>
            </div>
          </div>
          {change.problem && (
            <LabelError
              id="category-error"
              kind="category"
              problem={change.problem}
              attempt={change.attempt}
            />
          )}
        </form>
      ) : (
        <div className="flex items-center gap-2">
          {category ? (
            <Link
              href={`/categories/${category.id}`}
              className={`${valueName} font-semibold text-primary underline underline-offset-2`}
            >
              <span className="min-w-0 wrap-anywhere">{category.name}</span>
            </Link>
          ) : (
            <span className={valueName}>Chưa phân loại</span>
          )}
          <button
            ref={changeRef}
            type="button"
            onClick={startChoice}
            disabled={!ready}
            aria-describedby="keyword-category"
            className={`${textButton} text-primary`}
          >
            Đổi
          </button>
        </div>
      )}
    </section>
  );
}

function TagSection({
  keywordId,
  tags,
  allTags,
}: {
  keywordId: string;
  tags: Label[];
  allTags: Label[];
}) {
  const headingRef = useRef<HTMLHeadingElement>(null);
  const available = allTags.filter(
    (tag) => !tags.some((assigned) => assigned.id === tag.id),
  );

  return (
    <section aria-labelledby="keyword-tag" className={panel}>
      <h2 ref={headingRef} id="keyword-tag" tabIndex={-1} className={heading}>
        Tag
      </h2>
      {tags.length > 0 ? (
        <ul className="flex flex-wrap gap-x-2 gap-y-3 py-1.5">
          {tags.map((tag) => (
            <TagItem
              key={tag.id}
              keywordId={keywordId}
              tag={tag}
              headingRef={headingRef}
            />
          ))}
        </ul>
      ) : (
        <p className="text-sm text-muted">Chưa có tag nào.</p>
      )}
      <AddTagForm
        keywordId={keywordId}
        available={available}
        headingRef={headingRef}
      />
    </section>
  );
}

function TagItem({
  keywordId,
  tag,
  headingRef,
}: {
  keywordId: string;
  tag: Label;
  headingRef: RefObject<HTMLHeadingElement | null>;
}) {
  const ready = useReady();
  const change = useChange();
  const removeRef = useRef<HTMLButtonElement>(null);
  const errorId = `untag-error-${tag.id}`;

  async function remove() {
    const held = headingRef.current;
    if (!held || change.busyRef.current) return;

    held.focus();
    if (await change.send(() => removeTag(keywordId, tag.id))) {
      return moveFocus(held, removeRef.current);
    }
    // Before the reload, which takes this tag away.
    moveFocus(held, held);
    await change.refresh();
  }

  return (
    <>
      <li className="flex min-h-8 max-w-full items-center rounded-lg border border-line bg-page pl-2.5 text-sm">
        <span className="min-w-0 py-1 wrap-anywhere">{tag.name}</span>
        {/* A 44 px target; the negative margin keeps the tag itself small. */}
        <button
          ref={removeRef}
          type="button"
          onClick={remove}
          disabled={!ready || change.busy}
          aria-label={`Gỡ tag ${tag.name}`}
          aria-describedby={change.problem ? errorId : undefined}
          className="-my-[7px] grid size-11 flex-none place-items-center rounded-lg text-muted hover:text-danger focus-visible:-outline-offset-[7px] disabled:opacity-60"
        >
          <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">
            <path
              d="M2 2l8 8M10 2l-8 8"
              stroke="currentColor"
              strokeWidth="1.75"
              strokeLinecap="round"
            />
          </svg>
        </button>
      </li>
      {change.problem && (
        <li className="w-full">
          <LabelError
            id={errorId}
            kind="tag"
            problem={change.problem}
            attempt={change.attempt}
          />
        </li>
      )}
    </>
  );
}

/**
 * Shows nothing when no tag is left to add, but stays mounted: the request for
 * the last tag still has to finish here and move the focus.
 */
function AddTagForm({
  keywordId,
  available,
  headingRef,
}: {
  keywordId: string;
  available: Label[];
  headingRef: RefObject<HTMLHeadingElement | null>;
}) {
  const ready = useReady();
  const change = useChange();
  const [choice, setChoice] = useState("");
  const selectRef = useRef<HTMLSelectElement>(null);

  // At first, and when a reload has taken the chosen tag away.
  if (available.length > 0 && !available.some((tag) => tag.id === choice)) {
    setChoice(available[0].id);
  }

  async function add(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const held = selectRef.current;
    if (!held || change.busyRef.current) return;

    held.focus();
    if (await change.send(() => addTag(keywordId, choice))) {
      return moveFocus(held, held);
    }
    await change.refresh();
    // The select is gone when no tag is left to add.
    moveFocus(held, selectRef.current ?? headingRef.current);
  }

  if (available.length === 0) return null;

  return (
    <form onSubmit={add} className="flex min-w-0 flex-col gap-1.5">
      <label htmlFor="add-tag" className="text-sm font-semibold">
        Thêm tag
      </label>
      <div className="flex flex-wrap gap-2">
        <select
          ref={selectRef}
          id="add-tag"
          value={choice}
          // Stays enabled while saving, so that it can hold the focus.
          onChange={(event) => {
            if (!change.busyRef.current) setChoice(event.target.value);
          }}
          aria-describedby={change.problem ? "add-tag-error" : undefined}
          className={select}
        >
          {available.map(({ id, name }) => (
            <option key={id} value={id}>
              {name}
            </option>
          ))}
        </select>
        <button
          type="submit"
          disabled={!ready || change.busy}
          className={primaryButton}
        >
          Thêm
        </button>
      </div>
      {change.problem && (
        <LabelError
          id="add-tag-error"
          kind="tag"
          problem={change.problem}
          attempt={change.attempt}
        />
      )}
    </form>
  );
}
