import Link from "next/link";

import { Badge } from "@/components/badge";
import type { EvaluatedAnswer, EvaluatedItem, EvaluatedVariant } from "@/control-plane/schema";
import { verdict } from "@/words/evaluations";
import { duration } from "@/words/numbers";

type Parts = { team: string; variants: EvaluatedVariant[]; items: EvaluatedItem[] };

/** Each question with the answers of all versions and models, one beside the other. */
export function Answers({ team, variants, items }: Parts) {
  return (
    <ul className="divide-line divide-y">
      {items.map((item) => (
        <li key={item.id} className="grid gap-3 px-5 py-4">
          <Question item={item} />
          <ul className="grid gap-3 sm:grid-cols-2">
            {variants.map((variant) => {
              const answer = item.answers.find((one) => one.variant_id === variant.id);
              return answer && <OneAnswer key={variant.id} team={team} variant={variant} answer={answer} />;
            })}
          </ul>
        </li>
      ))}
    </ul>
  );
}

function Question({ item }: { item: EvaluatedItem }) {
  const variables = Object.entries(item.variables).map(([name, value]) => `${name} = ${value}`);
  return (
    <div>
      <p className="font-medium whitespace-pre-wrap">{item.message || variables.join(", ") || "The prompt alone"}</p>
      {item.message && variables.length > 0 && <p className="text-muted text-xs">{variables.join(", ")}</p>}
      <p className="mt-1 whitespace-pre-wrap">
        <span className="text-muted">Expected: </span>
        {item.expected}
      </p>
    </div>
  );
}

function OneAnswer({ team, variant, answer }: { team: string; variant: EvaluatedVariant; answer: EvaluatedAnswer }) {
  const { word, tone } = verdict(answer.score);
  return (
    <li className="border-line grid min-w-0 content-start gap-2 rounded-lg border p-3">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <span className="text-muted">
          Version {variant.number}, <code>{variant.model}</code>
        </span>
        <Badge tone={tone}>{word}</Badge>
      </div>
      {answer.answer && (
        <p className="max-h-60 overflow-y-auto break-words whitespace-pre-wrap" tabIndex={0}>
          {answer.answer}
        </p>
      )}
      {(answer.error || answer.reason) && <p className="text-muted text-xs">{answer.error || answer.reason}</p>}
      <p className="text-muted text-xs">
        {duration(answer.latency_ms)}
        {answer.request_id && (
          <>
            {" · "}
            <Link
              href={`/teams/${team}/traces/${answer.request_id}`}
              prefetch={false}
              className="underline underline-offset-4"
            >
              Open the request
            </Link>
          </>
        )}
      </p>
    </li>
  );
}
