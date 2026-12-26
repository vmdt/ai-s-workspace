"use client";

import { type FormEvent, useState, useSyncExternalStore } from "react";
import { api } from "@/lib/api/browser";
import { invalidEmail, signInErrorMessage } from "./messages";

type Errors = { email?: string; password?: string; form?: string };

const noSubscription = () => () => {};

export function SignInForm({ returnTo }: { returnTo: string }) {
  // False until JavaScript runs, so the browser cannot submit the form itself.
  const ready = useSyncExternalStore(
    noSubscription,
    () => true,
    () => false,
  );
  const [sending, setSending] = useState(false);
  const [errors, setErrors] = useState<Errors>({});

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (sending) return;

    const fields = event.currentTarget.elements;
    const emailField = fields.namedItem("email") as HTMLInputElement;
    const passwordField = fields.namedItem("password") as HTMLInputElement;
    const email = emailField.value.trim();
    const password = passwordField.value;

    const found: Errors = {};
    if (!email) found.email = "Nhập email.";
    else if (emailField.validity.typeMismatch) found.email = invalidEmail;
    if (!password) found.password = "Nhập mật khẩu.";
    setErrors(found);
    if (found.email) return emailField.focus();
    if (found.password) return passwordField.focus();

    setSending(true);
    try {
      const { response, error } = await api.POST("/api/auth/sign-in", {
        body: { email, password },
      });
      if (response.ok) {
        // A full page load, so nothing from the signed-out state remains.
        window.location.assign(returnTo);
        return;
      }
      // While the backend is down the body is plain text, without these fields.
      const detail = error?.error;
      setErrors({
        form: signInErrorMessage({
          status: response.status,
          code: detail?.code,
          field: detail?.field ?? undefined,
        }),
      });
    } catch {
      setErrors({ form: signInErrorMessage({}) });
    }
    setSending(false);
  }

  return (
    <form
      method="post"
      noValidate
      onSubmit={submit}
      className="flex flex-col gap-5"
    >
      <Field
        label="Email"
        name="email"
        type="email"
        autoComplete="email"
        error={errors.email}
      />
      <Field
        label="Mật khẩu"
        name="password"
        type="password"
        autoComplete="current-password"
        error={errors.password}
      />
      {errors.form && (
        <p role="alert" className="text-sm text-danger">
          {errors.form}
        </p>
      )}
      <button
        type="submit"
        disabled={!ready || sending}
        className="min-h-11 rounded-lg bg-primary px-4 text-sm font-semibold text-white disabled:opacity-60"
      >
        {sending ? "Đang đăng nhập…" : "Đăng nhập"}
      </button>
    </form>
  );
}

function Field({
  label,
  name,
  error,
  ...input
}: {
  label: string;
  name: string;
  type: string;
  autoComplete: string;
  error?: string;
}) {
  const errorId = `${name}-error`;
  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={name} className="text-sm font-semibold">
        {label}
      </label>
      <input
        id={name}
        name={name}
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? errorId : undefined}
        className="min-h-[46px] w-full rounded-lg border border-field bg-white px-3.5 text-[15px] aria-invalid:border-danger"
        {...input}
      />
      {error && (
        <p id={errorId} role="alert" className="text-sm text-danger">
          {error}
        </p>
      )}
    </div>
  );
}
