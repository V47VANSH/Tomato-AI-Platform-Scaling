"use server";

import { cookies, headers } from "next/headers";
import { redirect } from "next/navigation";

import { endSession, openAccount } from "@/control-plane/frame";
import type { Me } from "@/control-plane/schema";
import { SESSION_COOKIE, sessionCookie } from "@/session/cookie";
import { findSession } from "@/session/current";
import { readNext, SIGN_IN } from "@/session/doors";
import { type Session, type SessionAnswer, signIn, signOut } from "@/session/login-service";
import { signInAsVisitor } from "@/session/visitors";

type Refusal = { message: string; email: string } | null;

const WORDS: Record<Exclude<SessionAnswer["kind"], "session">, string> = {
  // Never which of the two was wrong: that would tell a stranger who has an account.
  refused: "This email and password do not fit together.",
  "too often": "Too many tries. Please wait a few minutes.",
  away: "The login service does not answer. Please try again in a moment.",
};

export async function signInHere(_: Refusal, form: FormData): Promise<Refusal> {
  const email = String(form.get("email") ?? "").trim();
  const answer = await signIn(email, String(form.get("password") ?? ""));
  if (answer.kind !== "session") return { message: WORDS[answer.kind], email };
  await enter(answer.session);
  redirect(readNext(String(form.get("next") ?? "")));
}

/** With one of the two buttons for visitors. The form says only which one was pressed. */
export async function visitHere(_: string | null, form: FormData): Promise<string | null> {
  const answer = await signInAsVisitor(form.get("visitor"));
  if (answer.kind === "refused") return "This is closed at the moment.";
  if (answer.kind !== "session") return WORDS[answer.kind];
  const me = await enter(answer.session);
  // Who comes for the whole platform may be in some teams too, to see there what a change does.
  const platform = form.get("visitor") === "platform" && me?.teams.find((team) => team.is_platform);
  redirect(platform ? `/teams/${platform.id}/teams` : "/");
}

async function enter(session: Session): Promise<Me | undefined> {
  const me = await openAccount(session);
  const isEncrypted = (await headers()).get("x-forwarded-proto") === "https";
  (await cookies()).set(sessionCookie(session, isEncrypted));
  return me;
}

export async function signOutHere(): Promise<void> {
  const session = await findSession();
  if (session) await Promise.all([endSession(session), signOut(session)]);
  (await cookies()).delete(SESSION_COOKIE);
  redirect(SIGN_IN);
}
