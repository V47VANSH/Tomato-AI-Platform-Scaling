"use client";

import { useState } from "react";

import { Card } from "@/components/card";
import { CopyButton } from "@/components/copy-button";
import type { Question } from "@/gateway/ask";
import { type Language, LANGUAGES, writeCode } from "@/words/snippets";

/** The last question as code. Before the first one: what would be sent now. */
export function Code({ gateway, question }: { gateway: string; question: Question }) {
  const [language, setLanguage] = useState<Language>("curl");
  const code = writeCode(language, gateway, question);
  return (
    <Card
      title="The same in code"
      about="With a key of this team in TOMATO_API_KEY. Any program for OpenAI works: only the address and the key are ours."
      actions={
        <>
          <div role="group" aria-label="Language" className="border-line flex rounded-lg border p-0.5">
            {LANGUAGES.map((name) => (
              <button
                key={name}
                type="button"
                aria-pressed={name === language}
                onClick={() => setLanguage(name)}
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
        aria-label={`${language} code`}
        className="bg-raised max-h-96 overflow-auto rounded-lg p-3 font-mono text-xs"
      >
        <code>{code}</code>
      </pre>
    </Card>
  );
}
