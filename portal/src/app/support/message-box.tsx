"use client";

import { type KeyboardEvent, useActionState, useEffect, useRef } from "react";

import { type Sent, send } from "@/app/support/actions";
import { Button } from "@/components/button";
import { Notice } from "@/components/notice";

type Parts = { beginnings: string[]; isBusy: boolean };

/** Where the customer writes. Enter sends, and Shift with Enter begins a new line. */
export function MessageBox({ beginnings, isBusy }: Parts) {
  const [state, action, isSending] = useActionState<Sent, FormData>(send, { sent: 0, problem: "" });
  const form = useRef<HTMLFormElement>(null);
  const end = useRef<HTMLDivElement>(null);
  const isClosed = isBusy || isSending;

  // A new message or a new answer is at the end of the page. With braces: some browsers give a promise back here, and
  // React would take it for the function that tidies up.
  useEffect(() => {
    end.current?.scrollIntoView({ block: "end" });
  }, [state.sent, isBusy]);

  function sendWithEnter(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing) return;
    event.preventDefault();
    if (!isClosed) form.current?.requestSubmit();
  }

  return (
    <div className="grid gap-3">
      {state.problem && <Notice kind="warning">{state.problem}</Notice>}
      {beginnings.length > 0 && (
        <form action={action} className="flex flex-wrap gap-2" aria-label="Quick beginnings">
          {beginnings.map((words) => (
            <button
              key={words}
              name="message"
              value={words}
              disabled={isClosed}
              className="border-line bg-surface hover:bg-raised rounded-full border px-3.5 py-2 text-left disabled:opacity-50"
            >
              {words}
            </button>
          ))}
        </form>
      )}
      <form ref={form} action={action} className="border-line bg-surface flex items-end gap-2 rounded-2xl border p-2">
        <textarea
          name="message"
          aria-label="Your message"
          placeholder="Write what was wrong with your order"
          rows={2}
          maxLength={2000}
          required
          onKeyDown={sendWithEnter}
          className="placeholder:text-muted min-w-0 flex-1 resize-none bg-transparent px-2 py-1.5"
        />
        <Button type="submit" look="main" disabled={isClosed}>
          Send
        </Button>
      </form>
      <div ref={end} />
    </div>
  );
}
