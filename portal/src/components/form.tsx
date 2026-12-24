"use client";

import { LoaderCircle } from "lucide-react";
import { type ReactNode, startTransition, useActionState, useEffect, useRef } from "react";

import { Button } from "@/components/button";
import { Notice } from "@/components/notice";
import type { Outcome } from "@/control-plane/answers";

/** A function on the server side of the console that makes one change. */
export type Change = (before: Outcome, form: FormData) => Promise<Outcome>;

type Parts = {
  change: Change;
  children: ReactNode;
  submit: string;
  isDanger?: boolean;
  isDisabled?: boolean;
  onDone?: (secret?: string) => void;
  beside?: ReactNode; // another button in the last line
};

/** A form that says what went wrong and keeps what was typed. */
export function Form({ change, children, submit, isDanger, isDisabled, onDone, beside }: Parts) {
  const [outcome, send, isSending] = useActionState<Outcome, FormData>(change, { kind: "not yet" });
  const done = useRef(onDone);
  useEffect(() => {
    done.current = onDone;
  });
  useEffect(() => {
    if (outcome.kind === "done") done.current?.(outcome.secret);
  }, [outcome]);

  return (
    <form
      method="post"
      className="grid gap-4"
      onSubmit={(event) => {
        // Not by "action": React would empty the form, also when the answer is no.
        event.preventDefault();
        const form = new FormData(event.currentTarget);
        startTransition(() => send(form));
      }}
    >
      {outcome.kind === "refused" && <Notice kind="bad">{outcome.message}</Notice>}
      {children}
      <div className="flex flex-wrap items-center justify-end gap-2">
        {beside}
        <Button type="submit" look={isDanger ? "danger" : "main"} disabled={isSending || isDisabled}>
          {isSending && <LoaderCircle className="size-4 animate-spin" aria-hidden="true" />}
          {submit}
        </Button>
      </div>
    </form>
  );
}
