import Link from "next/link";

export function NotFoundMessage({
  children,
  href = "/library",
  label = "Về thư viện",
}: {
  children: string;
  href?: string;
  label?: string;
}) {
  return (
    <main className="flex min-h-dvh flex-col items-center justify-center gap-3 px-6 text-center">
      <p>{children}</p>
      <Link
        href={href}
        className="flex min-h-11 items-center font-semibold text-primary"
      >
        {label}
      </Link>
    </main>
  );
}
