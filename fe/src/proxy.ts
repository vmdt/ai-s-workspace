import { type NextRequest, NextResponse } from "next/server";
import { apiUrl } from "@/lib/env";

export const config = { matcher: "/api/:path*" };

/** Passes API calls to the backend, which makes every access decision. */
export function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  return NextResponse.rewrite(new URL(pathname + search, apiUrl()));
}
