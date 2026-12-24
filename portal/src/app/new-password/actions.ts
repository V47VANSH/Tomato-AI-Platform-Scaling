"use server";

import { redirect } from "next/navigation";

import { change, type Outcome, refused } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";

export async function chooseNewPassword(_: Outcome, form: FormData): Promise<Outcome> {
  const password = String(form.get("password") ?? "");
  if (password !== form.get("again")) return refused("The two passwords are not the same.", "again");
  const outcome = await change((await controlPlane()).POST("/api/me/password", { body: { password } }));
  return outcome.kind === "done" ? redirect("/") : outcome;
}
