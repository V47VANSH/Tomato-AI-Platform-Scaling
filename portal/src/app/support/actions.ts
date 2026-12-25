"use server";

import { revalidatePath } from "next/cache";
import { cookies, headers } from "next/headers";
import { redirect } from "next/navigation";

import { settings } from "@/settings";
import { Closed, enter, write } from "@/support/desk";
import { readVisitor, VISITOR_COOKIE, visitorCookie } from "@/support/visitor";

/** How it went, for the form. "sent" counts, so that the form notices each new one. */
export type Sent = { sent: number; problem: string };

export async function enterAs(who: string): Promise<void> {
  const known = await headers();
  // Our own proxy writes the last one. Whoever is outside can write what they like in front of it.
  const address = known.get("x-forwarded-for")?.split(",").at(-1)?.trim() ?? "";
  try {
    const visitor = await enter(who, address);
    const isEncrypted = known.get("x-forwarded-proto")?.startsWith("https") ?? false;
    (await cookies()).set(visitorCookie(visitor, settings.supportKey, isEncrypted));
  } catch (error) {
    if (!(error instanceof Closed)) throw error;
    redirect(`/support?problem=${encodeURIComponent(error.message.slice(0, 200))}`);
  }
  redirect("/support");
}

export async function leave(): Promise<void> {
  (await cookies()).delete({ name: VISITOR_COOKIE, path: "/support" });
  redirect("/support");
}

export async function send(before: Sent, form: FormData): Promise<Sent> {
  const visitor = readVisitor((await cookies()).get(VISITOR_COOKIE)?.value, settings.supportKey);
  if (!visitor) redirect("/support");
  const message = String(form.get("message") ?? "").trim();
  if (!message) return before;
  try {
    await write(visitor, message);
  } catch (error) {
    if (!(error instanceof Closed)) throw error;
    return { ...before, problem: error.message };
  }
  revalidatePath("/support");
  return { sent: before.sent + 1, problem: "" };
}
