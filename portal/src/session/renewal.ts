import "server-only";

import { renew, type Session, type SessionAnswer } from "@/session/login-service";

const EARLY = 60; // seconds: so the token does not end while the control plane is still working
const REMEMBERED = 10_000; // milliseconds

const running = new Map<string, Promise<SessionAnswer>>();

export function isEnding(session: Session, now = Date.now()): boolean {
  return session.endsAt - now / 1000 < EARLY;
}

/**
 * A page asks for several things at once, and each of them may find that the session is ending. The first one renews it,
 * and the others get the same answer: a session can be renewed only once.
 */
export function renewOnce(session: Session): Promise<SessionAnswer> {
  const known = running.get(session.renewWith);
  if (known) return known;
  const answer = renew(session);
  running.set(session.renewWith, answer);
  setTimeout(() => running.delete(session.renewWith), REMEMBERED).unref();
  return answer;
}
