import { NextResponse, type NextRequest } from "next/server";

// Fast redirect for visitors with no session cookie at all. This is only a
// convenience: the real checks (valid session, correct role) happen in the
// FastAPI backend on every API call.
const SESSION_COOKIE = "ct360_session";

export function middleware(req: NextRequest) {
  if (!req.cookies.has(SESSION_COOKIE)) {
    const url = req.nextUrl.clone();
    url.pathname = "/login";
    url.search = `?next=${encodeURIComponent(req.nextUrl.pathname)}`;
    return NextResponse.redirect(url);
  }
  return NextResponse.next();
}

export const config = {
  matcher: ["/admin/:path*", "/employee/:path*", "/change-password"],
};
