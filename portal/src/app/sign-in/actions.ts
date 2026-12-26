"use server";

import { cookies, headers } from "next/headers";
import { redirect } from "next/navigation";

import { endSession, openAccount } from "@/control-plane/frame";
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
  await enter(answer.session);
  redirect("/");
}

async function enter(session: Session): Promise<void> {
  await openAccount(session);
  const isEncrypted = (await headers()).get("x-forwarded-proto") === "https";
  (await cookies()).set(sessionCookie(session, isEncrypted));
}

export async function signOutHere(): Promise<void> {
  const session = await findSession();
  if (session) await Promise.all([endSession(session), signOut(session)]);
  (await cookies()).delete(SESSION_COOKIE);
  redirect(SIGN_IN);
}
