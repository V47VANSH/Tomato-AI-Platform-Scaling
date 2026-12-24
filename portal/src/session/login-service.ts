import "server-only";

import { settings } from "@/settings";

/** What the login service gives to somebody who signed in. */
export type Session = {
  accessToken: string; // says who they are. The control plane checks it at every request
  renewWith: string; // gets the next session, and works once
  endsAt: number; // of the access token, in seconds since 1970
};

export type SessionAnswer =
  | { kind: "session"; session: Session }
  | { kind: "refused" } // a wrong password, or a session that somebody has ended
  | { kind: "too often" }
  | { kind: "away" }; // nobody is wrong, and trying again later helps

const LONGEST_WAIT = 10_000; // Supabase is in Sydney and needs about half a second

export async function signIn(email: string, password: string): Promise<SessionAnswer> {
  return askForSession("password", { email, password });
}

export async function renew(session: Session): Promise<SessionAnswer> {
  return askForSession("refresh_token", { refresh_token: session.renewWith });
}

/** End the session at the login service too, so that a copy of it cannot be renewed. */
export async function signOut(session: Session): Promise<void> {
  try {
    await fetch(`${settings.loginService}/auth/v1/logout?scope=local`, {
      method: "POST",
      headers: { apikey: settings.loginKey, Authorization: `Bearer ${session.accessToken}` },
      signal: AbortSignal.timeout(LONGEST_WAIT),
    });
  } catch {
    // The person leaves in any case: their browser forgets the session.
  }
}

async function askForSession(kind: "password" | "refresh_token", body: object): Promise<SessionAnswer> {
  let answer: Response;
  try {
    answer = await fetch(`${settings.loginService}/auth/v1/token?grant_type=${kind}`, {
      method: "POST",
      headers: { apikey: settings.loginKey, "Content-Type": "application/json" },
      body: JSON.stringify(body),
      cache: "no-store",
      signal: AbortSignal.timeout(LONGEST_WAIT),
    });
    if (answer.status === 429) return { kind: "too often" };
    if (answer.status >= 500) return { kind: "away" };
    if (!answer.ok) return { kind: "refused" };
    const given = await answer.json();
    return {
      kind: "session",
      session: { accessToken: given.access_token, renewWith: given.refresh_token, endsAt: given.expires_at },
    };
  } catch {
    return { kind: "away" };
  }
}
