"use client";

import { useState } from "react";

import { type Result, tryTool } from "@/app/teams/[team]/tools/[server]/use-tool";
import { FormDialog } from "@/components/dialog";
import { TextArea } from "@/components/field";
import { Notice } from "@/components/notice";
import type { Outcome } from "@/control-plane/answers";

type Parts = { team: string; server: string; tool: string; example: string; changesSomething: boolean };

/** One call with values that somebody types in. It goes through the gateway, like that of an agent. */
export function TryTool({ team, server, tool, example, changesSomething }: Parts) {
  const [result, setResult] = useState<Result>();

  async function call(_: Outcome, form: FormData): Promise<Outcome> {
    setResult(undefined);
    setResult(await tryTool(team, server, tool, String(form.get("arguments"))));
    return { kind: "not yet" }; // the window stays open, with the answer in it
  }

  return (
    <FormDialog
      open="Try"
      of={tool}
      isSmall
      title={`Try ${tool}`}
      about="In your name, and with all rules of your team."
      change={call}
      submit="Call it"
    >
      {changesSomething && <Notice kind="warning">This is no exercise: the call really does it.</Notice>}
      <TextArea
        label="Values"
        name="arguments"
        rows={6}
        defaultValue={example}
        className="font-mono text-xs"
        spellCheck={false}
        hint="As JSON."
      />
      {result && (
        <div role="status" className="grid gap-1.5">
          <span className={`font-medium ${result.isGood ? "text-good" : "text-bad"}`}>
            {result.isGood ? "It answered" : "It did not work"}
          </span>
          <pre className="bg-raised max-h-64 overflow-auto rounded-lg p-3 text-xs whitespace-pre-wrap">
            {result.text}
          </pre>
        </div>
      )}
    </FormDialog>
  );
}
