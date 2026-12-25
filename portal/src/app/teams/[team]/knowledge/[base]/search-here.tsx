"use client";

import { useState } from "react";

import { type Result, tryTool } from "@/app/teams/[team]/tools/[server]/use-tool";
import { Card } from "@/components/card";
import { Field } from "@/components/field";
import { Form } from "@/components/form";
import type { Outcome } from "@/control-plane/answers";

/** A search as an agent does it: through the gateway, in the name of whoever is signed in. */
export function SearchHere({ team, base }: { team: string; base: string }) {
  const [result, setResult] = useState<Result>();

  async function search(_: Outcome, form: FormData): Promise<Outcome> {
    setResult(undefined);
    setResult(await tryTool(team, base, "search", JSON.stringify({ question: form.get("question") })));
    return { kind: "not yet" };
  }

  return (
    <Card title="Try a search" about="You see exactly what a model reads.">
      <div className="grid gap-4">
        <Form change={search} submit="Search">
          <Field label="Question" name="question" maxLength={1000} required />
        </Form>
        {result && (
          <pre
            role="status"
            className={`bg-raised max-h-96 overflow-auto rounded-lg p-3 text-xs whitespace-pre-wrap ${result.isGood ? "" : "text-bad"}`}
          >
            {result.text}
          </pre>
        )}
      </div>
    </Card>
  );
}
