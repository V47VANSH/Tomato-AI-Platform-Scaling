import "server-only";

import type { SessionAnswer } from "@/session/login-service";
import { signIn } from "@/session/login-service";
import { settings } from "@/settings";

/** What a button on the sign-in page can ask for. Who that is, and the password, only the server side knows. */
export const VISITORS = ["platform", "team"] as const;
export type Visitor = (typeof VISITORS)[number];

// The login service counts all sign-ins that come from this console together. So a stranger who presses a button again
// and again is stopped here, before the employees cannot sign in any more.
const MOST_IN_A_MINUTE = 20;
let recent: number[] = [];

export async function signInAsVisitor(wish: unknown): Promise<SessionAnswer> {
  const accounts = settings.visitors;
  const visitor = VISITORS.find((one) => one === wish);
  if (!accounts || !visitor) return { kind: "refused" };

  const now = Date.now();
  recent = recent.filter((time) => time > now - 60_000);
  if (recent.length >= MOST_IN_A_MINUTE) return { kind: "too often" };
  recent.push(now);
  return signIn(accounts.emails[visitor], accounts.password);
}
