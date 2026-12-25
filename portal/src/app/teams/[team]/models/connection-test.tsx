"use client";

import { LoaderCircle } from "lucide-react";
import { type ReactNode, useState, useTransition } from "react";

import { type Result, testConnection } from "@/app/teams/[team]/models/test-connection";
import { Button } from "@/components/button";
import type { KindOfModel } from "@/words/providers";

type Props = { team: string; model: string; kind: KindOfModel; beside: ReactNode };

/** Does this model answer at all? It costs what a few words cost. "beside": another button in the same line. */
export function ConnectionTest({ team, model, kind, beside }: Props) {
  const [result, setResult] = useState<Result>();
  const [isAsking, startAsking] = useTransition();

  function ask() {
    setResult(undefined);
    startAsking(async () => setResult(await testConnection(team, model, kind)));
  }

  return (
    <div className="grid justify-items-end gap-1">
      <div className="flex gap-1">
        <Button isSmall onClick={ask} disabled={isAsking} aria-label={`Test: ${model}`}>
          {isAsking && <LoaderCircle className="size-3.5 animate-spin" aria-hidden="true" />}
          Test
        </Button>
        {beside}
      </div>
      <p
        role="status"
        className={`max-w-56 text-right text-xs whitespace-normal empty:hidden ${result?.isGood ? "text-good" : "text-bad"}`}
      >
        {result?.text}
      </p>
    </div>
  );
}
