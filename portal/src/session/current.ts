import "server-only";

import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { cache } from "react";

import { readSession, SESSION_COOKIE } from "@/session/cookie";
import { SIGN_IN } from "@/session/doors";
import type { Session } from "@/session/login-service";

/** The session of whoever asked for this page. Without one they go to the sign-in page. */
export const currentSession = cache(async (): Promise<Session> => {
  const session = await findSession();
  return session ?? redirect(SIGN_IN);
});

export async function findSession(): Promise<Session | null> {
  const jar = await cookies();
  return readSession(jar.get(SESSION_COOKIE)?.value);
}
