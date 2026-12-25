"use client";

import { X } from "lucide-react";
import { useRouter } from "next/navigation";
import { type ReactNode, useId, useRef, useState } from "react";

import { Button } from "@/components/button";
import { type Change, Form } from "@/components/form";
import { Secret } from "@/components/secret";

type Parts = {
  open: ReactNode; // what is written on the button that opens it
  of?: string; // what the button is about, for a screen reader: "Remove: Ravi" and not ten times "Remove"
  look?: "main" | "plain" | "danger" | "quiet";
  isSmall?: boolean;
  title: string;
  about?: ReactNode;
  change: Change;
  submit: string;
  isDanger?: boolean;
  children?: ReactNode;
  secretName?: string; // the change makes a secret of this name, which is shown before the window closes
};

/** A button, and the small window with a form that it opens. */
export function FormDialog({ open, of, look, isSmall, title, about, secretName, children, ...form }: Parts) {
  const router = useRouter();
  const window = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const [round, setRound] = useState(0); // a new number makes a new, empty form
  const [secret, setSecret] = useState<string>();

  function show() {
    setRound((number) => number + 1);
    setSecret(undefined);
    window.current?.showModal();
  }

  return (
    <>
      <Button look={look} isSmall={isSmall} onClick={show} aria-label={of && `${open}: ${of}`}>
        {open}
      </Button>
      <dialog
        ref={window}
        aria-labelledby={titleId}
        onClose={() => secret && router.refresh()} // see control-plane/answers.ts
        className="border-line bg-surface text-ink m-auto max-h-[90dvh] w-[min(34rem,calc(100vw-2rem))] overflow-y-auto rounded-xl border p-0 text-left whitespace-normal shadow-xl"
      >
        <div className="grid gap-4 p-5">
          <div className="flex items-start justify-between gap-4">
            <div>
              <h2 id={titleId} className="text-base font-semibold">
                {title}
              </h2>
              {about && !secret && <div className="text-muted mt-1">{about}</div>}
            </div>
            <Button look="quiet" isSmall aria-label="Close" onClick={() => window.current?.close()}>
              <X className="size-4" aria-hidden="true" />
            </Button>
          </div>
          {secretName && secret ? (
            <Secret name={secretName} value={secret} />
          ) : (
            <Form
              key={round}
              {...form}
              onDone={(given) => (given ? setSecret(given) : window.current?.close())}
              beside={<Button onClick={() => window.current?.close()}>Cancel</Button>}
            >
              {children}
            </Form>
          )}
        </div>
      </dialog>
    </>
  );
}
