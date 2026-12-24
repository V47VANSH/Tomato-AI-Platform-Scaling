import type { Session } from "@/session/login-service";

/**
 * The session is kept in one cookie. "httpOnly" hides it from every script on the page, so also from one that somebody
 * managed to smuggle in. Only our server side reads it.
 */
export const SESSION_COOKIE = "tomato-session";

const A_WEEK = 7 * 24 * 60 * 60; // in seconds. Whoever stays away longer signs in again

export function sessionCookie(session: Session, isEncrypted: boolean) {
  return {
    name: SESSION_COOKIE,
    value: write(session),
    httpOnly: true,
    sameSite: "lax", // another website cannot make the browser send it with a change
    secure: isEncrypted, // on a PC without https, a browser would otherwise throw it away
    path: "/",
    maxAge: A_WEEK,
  } as const;
}

export function write(session: Session): string {
  return Buffer.from(JSON.stringify(session)).toString("base64url");
}

/** Null if there is none, or if it is not one of ours. The browser can send anything. */
export function readSession(text: string | undefined): Session | null {
  if (!text) return null;
  try {
    const { accessToken, renewWith, endsAt } = JSON.parse(Buffer.from(text, "base64url").toString("utf8"));
    const isWhole = typeof accessToken === "string" && typeof renewWith === "string" && Number.isFinite(endsAt);
    return isWhole ? { accessToken, renewWith, endsAt } : null;
  } catch {
    return null;
  }
}
