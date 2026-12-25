"use client";

import { type ReactNode, useState } from "react";

import { Card } from "@/components/card";
import { CopyButton } from "@/components/copy-button";

type Parts = {
  title: string;
  about: ReactNode;
  versions: Record<string, string>; // the same for several languages or programs
  choiceOf: string; // what somebody chooses between: "Language"
};

/** A text to copy, in several versions of which one is shown. */
export function CodeCard({ title, about, versions, choiceOf }: Parts) {
  const names = Object.keys(versions);
  const [chosen, choose] = useState(names[0] ?? "");
  const code = versions[chosen] ?? "";
  return (
    <Card
      title={title}
      about={about}
      actions={
        <>
          <div role="group" aria-label={choiceOf} className="border-line flex rounded-lg border p-0.5">
            {names.map((name) => (
              <button
                key={name}
                type="button"
                aria-pressed={name === chosen}
                onClick={() => choose(name)}
                className="text-muted hover:text-ink aria-pressed:bg-accent-soft aria-pressed:text-accent h-7 rounded-md px-2.5 text-xs font-medium"
              >
                {name}
              </button>
            ))}
          </div>
          <CopyButton text={code} />
        </>
      }
    >
      <pre
        tabIndex={0}
        role="region"
        aria-label={`${chosen} code`}
        className="bg-raised max-h-96 overflow-auto rounded-lg p-3 font-mono text-xs"
      >
        <code>{code}</code>
      </pre>
    </Card>
  );
}
