"use client";

import { type ReactNode, useState } from "react";

import { type Change, Form } from "@/components/form";

type Parts = { change: Change; submit: string; mayEdit: boolean; children: ReactNode };

/** A form that is a page of its own. It says when it has saved. Whoever may not change it can still read it. */
export function SavedForm({ change, submit, mayEdit, children }: Parts) {
  const [isSaved, setSaved] = useState(false);
  if (!mayEdit) {
    return (
      <fieldset disabled className="grid gap-6">
        <p className="text-muted">Your role can look at these settings and not change them.</p>
        {children}
      </fieldset>
    );
  }
  return (
    <div onInput={() => setSaved(false)}>
      <Form
        change={change}
        submit={submit}
        onDone={() => setSaved(true)}
        beside={
          <span role="status" className="text-good mr-auto">
            {isSaved && "Saved. It counts within a second."}
          </span>
        }
      >
        <div className="grid gap-6">{children}</div>
      </Form>
    </div>
  );
}
