"use client";

export default function ErrorPage({ retry }: { retry: () => void }) {
  return (
    <main className="flex min-h-dvh flex-col items-center justify-center gap-3 px-6 text-center">
      <p role="alert">Chưa tải được trang này. Có thể hệ thống đang gián đoạn.</p>
      <button
        type="button"
        onClick={() => retry()}
        className="min-h-11 rounded-lg bg-primary px-4 text-sm font-semibold text-white"
      >
        Thử lại
      </button>
    </main>
  );
}
