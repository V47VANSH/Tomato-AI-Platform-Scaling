/** Every request comes through here first: is there a session, is it ending, and what may the page load? */

import { type NextRequest, NextResponse } from "next/server";

import { readSession, SESSION_COOKIE, sessionCookie } from "@/session/cookie";
import { isOpen, signInAddress } from "@/session/doors";
import type { Session } from "@/session/login-service";
import { isEnding, renewOnce } from "@/session/renewal";
import { contentRules, SAFETY_HEADERS } from "@/session/safety-headers";

export async function proxy(request: NextRequest): Promise<NextResponse> {
  const old = readSession(request.cookies.get(SESSION_COOKIE)?.value);
  const session = old && isEnding(old) ? await keepAlive(old) : old;
  const { pathname, search } = request.nextUrl;

  // A form or a script gets its answer from the code it asked. It could do nothing with the sign-in page.
  const isPage = request.method === "GET" && !pathname.startsWith("/api/");
  if (!session && isPage && !isOpen(pathname)) {
    return withSafety(NextResponse.redirect(new URL(signInAddress(pathname + search), request.url)));
  }

  const nonce = crypto.randomUUID();
  const rules = contentRules(nonce);
  const isNew = session !== null && session !== old;
  if (isNew) request.cookies.set(SESSION_COOKIE, sessionCookie(session, isEncrypted(request)).value);
  const headers = new Headers(request.headers);
  headers.set("Content-Security-Policy", rules); // Next.js reads the nonce here and writes it into its own scripts
  const answer = NextResponse.next({ request: { headers } });
  if (isNew) answer.cookies.set(sessionCookie(session, isEncrypted(request)));
  if (old && !session) answer.cookies.delete(SESSION_COOKIE);
  answer.headers.set("Content-Security-Policy", rules);
  return withSafety(answer);
}

/** Null: somebody ended this session. If the login service is away, the old token may still be good for a moment. */
async function keepAlive(old: Session): Promise<Session | null> {
  const answer = await renewOnce(old);
  if (answer.kind === "session") return answer.session;
  return answer.kind === "refused" ? null : old;
}

function isEncrypted(request: NextRequest): boolean {
  return (request.headers.get("x-forwarded-proto") ?? request.nextUrl.protocol).startsWith("https");
}

function withSafety(answer: NextResponse): NextResponse {
  for (const [name, value] of Object.entries(SAFETY_HEADERS)) answer.headers.set(name, value);
  return answer;
}

// Not for files that are the same for everybody.
export const config = { matcher: "/((?!_next/static|_next/image|icon.svg).*)" };
