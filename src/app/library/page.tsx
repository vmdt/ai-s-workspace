import type { Metadata } from "next";
import { requireUser } from "@/server/session";

export const metadata: Metadata = { title: "Thư viện" };

export default async function LibraryPage() {
  await requireUser("/library");
  return <h1>Thư viện</h1>;
}
