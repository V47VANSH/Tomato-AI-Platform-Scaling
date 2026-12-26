"use client";

import { useActionState } from "react";

import { signInHere } from "@/app/sign-in/actions";
import { Button } from "@/components/button";
import { Field } from "@/components/field";
import { Notice } from "@/components/notice";

export function SignInForm({ next, hasFocus }: { next: string; hasFocus: boolean }) {
  const [refusal, send, isSending] = useActionState(signInHere, null);
  return (
    // By "action", unlike our other forms: so it also works before the page's scripts are there. A form without a script
    // would write the password into the address.
    <form action={send} className="grid gap-4">
      {refusal && <Notice kind="bad">{refusal.message}</Notice>}
      <input type="hidden" name="next" value={next} />
      <Field
        label="Email"
        name="email"
        type="email"
        autoComplete="username"
        defaultValue={refusal?.email}
        required
        autoFocus={hasFocus}
      />
      <Field label="Password" name="password" type="password" autoComplete="current-password" required />
      <Button type="submit" look="main" disabled={isSending}>
        {isSending ? "Signing in…" : "Sign in"}
      </Button>
    </form>
  );
}
