import Link from "next/link";

import { Badge } from "@/components/badge";
import { Notice } from "@/components/notice";
import type { AgentStep, Turn } from "@/control-plane/schema";
import { RUNS, STEPS } from "@/words/agents";
import { duration } from "@/words/numbers";
import { moment } from "@/words/times";

const HIDDEN = "Your role may not read what was said.";

/** One question, what the agent did for it, and its answer. */
export function TurnOfTalk({ team, turn }: { team: string; turn: Turn }) {
  return (
    <li className="grid gap-3">
      <div className="bg-accent-soft ml-auto max-w-2xl rounded-xl px-4 py-3">
        <p className="break-words whitespace-pre-wrap">{turn.question || HIDDEN}</p>
        <p className="text-muted mt-1 text-xs">
          {moment(turn.created_at)}
          {turn.is_trial && `, trial of version ${turn.version}`}
        </p>
      </div>
      {turn.steps.length > 0 && (
        <details className="border-line bg-surface rounded-xl border px-4 py-3" open={turn.status !== "done"}>
          <summary className="cursor-pointer font-medium">
            {turn.steps.length === 1 ? "One step" : `${turn.steps.length} steps`}
          </summary>
          <ol className="mt-3 grid gap-3">
            {turn.steps.map((step, place) => (
              <Step key={place} team={team} step={step} />
            ))}
          </ol>
        </details>
      )}
      {turn.waits_for && (
        <Notice kind="warning">
          It waits until somebody allows this call of <code>{turn.waits_for.tool}</code>, with exactly these values:{" "}
          <code className="break-all">{turn.waits_for.arguments}</code>{" "}
          {turn.waits_for.is_mine
            ? "Somebody else has to decide, because it is for you. They find it here:"
            : "It is here:"}{" "}
          <Link href={`/teams/${team}/approvals`} prefetch={false} className="underline underline-offset-4">
            Tool approvals
          </Link>
        </Notice>
      )}
      <div role="status" className="border-line bg-surface max-w-3xl rounded-xl border px-4 py-3">
        {turn.status === "done" ? (
          <p className="break-words whitespace-pre-wrap">{turn.answer || HIDDEN}</p>
        ) : (
          <p>
            <Badge tone={RUNS[turn.status].tone}>{RUNS[turn.status].word}</Badge> {turn.problem}
          </p>
        )}
      </div>
    </li>
  );
}

function Step({ team, step }: { team: string; step: AgentStep }) {
  return (
    <li className="border-line grid gap-1 border-l-2 pl-3">
      <p>
        {STEPS[step.kind]} <code>{step.name}</code>{" "}
        <span className="text-muted text-xs">
          {duration(step.took_ms)}
          {step.request_id && (
            <>
              ,{" "}
              <Link href={`/teams/${team}/traces/${step.request_id}`} prefetch={false} className="underline">
                its trace
              </Link>
            </>
          )}
        </span>{" "}
        {step.is_error && <Badge tone="bad">went wrong</Badge>}
      </p>
      {step.arguments && step.arguments !== "{}" && <Text text={step.arguments} />}
      {step.result && <Text text={step.result} />}
    </li>
  );
}

function Text({ text }: { text: string }) {
  return (
    <pre className="bg-raised max-h-48 overflow-auto rounded-lg p-2.5 text-xs break-words whitespace-pre-wrap">
      {text}
    </pre>
  );
}
