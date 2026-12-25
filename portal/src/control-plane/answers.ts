import "server-only";

import { revalidatePath } from "next/cache";
import { notFound, redirect } from "next/navigation";

import { SIGN_IN } from "@/session/doors";

/** Where people go who still have the password that somebody else gave them. */
export const TEMPORARY_PASSWORD = "/new-password?why=temporary";

/** What the typed client gives back. "error" is what was written in a refusal. */
type Answer<Data> = { data?: Data; error?: unknown; response: Response };

/** A refusal of the control plane. Its words are for people, its code is for us. */
export type Refusal = { detail: string; code: string; field?: string | null };

/** How a change went, for the form that asked for it. A new key or password comes with it, to be shown once. */
export type Outcome =
  { kind: "not yet" } | { kind: "done"; secret?: string } | { kind: "refused"; message: string; field: string | null };

/** For a page: the answer, or the place where this person has to go first. */
export async function look<Data>(question: Promise<Answer<Data>>): Promise<Data> {
  const { data, error, response } = await question;
  if (response.ok) return data as Data;
  const refusal = readRefusal(error);
  leaveIfNeeded(response.status, refusal);
  if (response.status === 404) notFound();
  throw new Error(refusal.detail);
}

/** For a form: what the control plane says, also when it says no. "secret" finds in the answer what is shown once. */
export async function change<Data>(
  question: Promise<Answer<Data>>,
  secret?: (given: Data) => string,
): Promise<Outcome> {
  let answer: Answer<Data>;
  try {
    answer = await question;
  } catch {
    return refused("The platform does not answer. Nothing is certain about this change: please look, then try again.");
  }
  const { data, error, response } = answer;
  if (response.ok) {
    if (secret) {
      // The page behind the form stays as it is. Otherwise the button that opened the window could go away, and the window
      // with it, before anybody has copied the secret. components/dialog.tsx loads the page again afterwards.
      return { kind: "done", secret: secret(data as Data) };
    }
    revalidatePath("/", "layout"); // the page behind the form shows the change at once
    return { kind: "done" };
  }
  const refusal = readRefusal(error);
  leaveIfNeeded(response.status, refusal);
  return { kind: "refused", message: refusal.detail, field: refusal.field ?? null };
}

/** For a form that makes something with a page of its own. It goes there. */
export async function makeAndOpen<Made>(
  question: Promise<Answer<Made>>,
  pageOf: (made: Made) => string | Promise<string>,
): Promise<Outcome> {
  const outcome = await change(question);
  if (outcome.kind !== "done") return outcome;
  return redirect(await pageOf((await question).data as Made));
}

export function refused(message: string, field: string | null = null): Outcome {
  return { kind: "refused", message, field };
}

/** The three cases in which no page of the console can be shown. */
function leaveIfNeeded(status: number, refusal: Refusal): void {
  if (status === 401) redirect(`${SIGN_IN}?why=ended`);
  if (refusal.code === "password_change_needed") redirect(TEMPORARY_PASSWORD);
  if (refusal.code === "no_account") redirect("/no-account");
}

export function readRefusal(error: unknown): Refusal {
  const isOne = typeof error === "object" && error !== null && "detail" in error && typeof error.detail === "string";
  if (isOne) return error as Refusal;
  return { detail: "Something went wrong inside the platform. It has been written down.", code: "unknown" };
}
