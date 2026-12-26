"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { lookUp } from "@/app/teams/[team]/playground/actions";
import { Badge } from "@/components/badge";
import type { Trace } from "@/control-plane/schema";
import { count, duration, exactRupees } from "@/words/numbers";
import { describeGuards } from "@/words/traces";

/** Who answered, how long it took and what it cost, as the platform wrote it down. */
export function AnswerFacts({ team, request }: { team: string; request: string }) {
  const [trace, setTrace] = useState<Trace | null>();
  useEffect(() => {
    let isWanted = true;
    void lookUp(team, request).then((found) => isWanted && setTrace(found));
    return () => {
      isWanted = false;
    };
  }, [team, request]);

  if (trace === undefined) return <p className="text-muted text-xs">Looking up time and cost …</p>;
  if (trace === null)
    return <p className="text-muted text-xs">Its trace has not arrived yet. Look under Request traces.</p>;
  const { served_model, served_provider, first_token_ms, total_ms, input_tokens, output_tokens } = trace;
  return (
    <div className="text-muted flex flex-wrap items-center gap-x-3 gap-y-1 text-xs tabular-nums">
      {served_model && (
        <span>
          <code className="text-ink">{served_model}</code> of {served_provider}
        </span>
      )}
      <span>
        {first_token_ms !== null && `first word ${duration(first_token_ms)}, `}all {duration(total_ms)}
      </span>
      <span>
        {count(input_tokens)} tokens read, {count(output_tokens)} written
      </span>
      <span className="text-ink font-medium">{exactRupees(trace.cost_micro_inr)}</span>
      {trace.fallback_count > 0 && <Badge tone="warning">after {trace.fallback_count} that failed</Badge>}
      {trace.guardrail_actions.length > 0 && <Badge tone="info">found {describeGuards(trace)}</Badge>}
      <Link href={`/teams/${team}/traces/${request}`} prefetch={false} className="underline underline-offset-2">
        Open the request
      </Link>
    </div>
  );
}
