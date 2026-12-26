import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { safeReturnPath } from "@/lib/return-path";
import { getCurrentUser } from "@/server/session";
import { Illustration } from "./illustration";
import { SignInForm } from "./sign-in-form";

export const metadata: Metadata = { title: "Đăng nhập" };

export default async function SignInPage({
  searchParams,
}: PageProps<"/sign-in">) {
  const returnTo = safeReturnPath((await searchParams).next);
  if (await getCurrentUser()) redirect(returnTo);

  return (
    <div className="flex min-h-dvh bg-white">
      <main className="flex flex-1 items-center justify-center px-8 py-12">
        <div className="flex w-full max-w-[380px] flex-col gap-5">
          <p className="font-bold text-primary">AI Study Workspace</p>
          <h1 className="text-[34px] leading-[42px] font-bold tracking-[-0.02em]">
            Đăng nhập
          </h1>
          {returnTo.startsWith("/keywords/") && (
            <p
              role="status"
              className="rounded-[10px] bg-notice px-4 py-3 text-sm text-notice-ink"
            >
              Bạn cần đăng nhập để mở keyword này.
            </p>
          )}
          <SignInForm returnTo={returnTo} />
          <p className="text-sm text-muted">
            Quên mật khẩu? Hãy liên hệ người quản trị.
          </p>
        </div>
      </main>
      <div className="flex flex-1 items-center justify-center bg-primary p-8 max-[900px]:hidden">
        <Illustration />
      </div>
    </div>
  );
}
