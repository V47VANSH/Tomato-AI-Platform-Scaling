"use client";

import { LoaderCircle } from "lucide-react";
import { startTransition, useActionState } from "react";

import { type Explained, type Explanation, explain } from "@/app/teams/[team]/routes/explain";
import { STRATEGIES, type Strategy } from "@/app/teams/[team]/routes/strategies";
import { Badge } from "@/components/badge";
import { Button } from "@/components/button";
import { Card } from "@/components/card";
import { CheckBox, Choice, Field } from "@/components/field";
import { Notice } from "@/components/notice";
import { duration } from "@/words/numbers";
import { DATA_LEVELS } from "@/words/providers";

/** "Which model would answer now, and why?" The gateway goes the way of a real request, and stops before it asks anybody. */
export function WhoAnswers({ team, routes, models }: { team: string; routes: string[]; models: string[] }) {
  const [result, send, isAsking] = useActionState<Explained, FormData>(explain.bind(null, team), null);
  return (
    <Card
      title="Which model would answer now?"
      about="Describe a request, and see where it would go and why. No model is asked, and it costs nothing."
    >
      <form
        method="post"
        className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4"
        onSubmit={(event) => {
          event.preventDefault(); // as in components/form.tsx: what was typed stays
          const form = new FormData(event.currentTarget);
          startTransition(() => send(form));
        }}
      >
        <Choice label="It asks for" name="model">
          <option value="auto">auto</option>
          <optgroup label="Virtual models">
            {routes.map((name) => (
              <option key={name}>{name}</option>
            ))}
          </optgroup>
          <optgroup label="Models">
            {models.map((name) => (
              <option key={name}>{name}</option>
            ))}
          </optgroup>
        </Choice>
        <Choice label="Its data" name="data_level" defaultValue="internal">
          {Object.entries(DATA_LEVELS).map(([level, { name }]) => (
            <option key={level} value={level}>
              {name}
            </option>
          ))}
        </Choice>
        <Field label="Labels" name="labels" placeholder="region=south, tier=gold" />
        <Field label="Conversation" name="session" placeholder="any name" />
        <div className="sm:col-span-2 lg:col-span-3">
          <CheckBox label="It has tools" name="with_tools" />
        </div>
        <div className="flex justify-end sm:col-span-2 lg:col-span-1">
          <Button type="submit" look="main" disabled={isAsking}>
            {isAsking && <LoaderCircle className="size-4 animate-spin" aria-hidden="true" />}
            Explain
          </Button>
        </div>
      </form>
      <div role="status" className="mt-4 grid gap-3 empty:hidden">
        {result && "problem" in result && <Notice kind="bad">{result.problem}</Notice>}
        {result && "explanation" in result && <Way {...result.explanation} />}
      </div>
    </Card>
  );
}

function Way({ would_answer, route, strategy, models, not_shown, refusal }: Explanation) {
  const asked = models.filter((model) => model.is_asked);
  const leftOut = models.filter((model) => !model.is_asked);
  return (
    <>
      {refusal && <Notice kind="warning">It would be refused: {refusal.message}</Notice>}
      {!refusal && !would_answer && <Notice kind="warning">Nobody at this moment: all models are resting.</Notice>}
      {would_answer && (
        <p>
          <code className="font-medium">{would_answer}</code> would answer.{" "}
          <span className="text-muted">
            {strategy === "direct"
              ? "The request names a model. If it fails, the default virtual model takes over."
              : `Virtual model ${route}: ${STRATEGIES[strategy as Strategy].name.toLowerCase()}.`}
          </span>
        </p>
      )}
      {asked.length > 0 && (
        <ol className="grid gap-2" aria-label="Asked in this order">
          {asked.map((model, position) => (
            <li key={model.id}>
              <span className="text-muted">{position + 1}.</span> <code>{model.id}</code>{" "}
              {model.id === would_answer && <Badge tone="good">answers</Badge>}{" "}
              {model.rests_for_ms > 0 && (
                <Badge tone="warning">failed lately, rests for {duration(model.rests_for_ms)}</Badge>
              )}
              <span className="text-muted block text-xs">
                {model.why}
                {model.first_word_ms !== null && ` Its first word came after ${duration(model.first_word_ms)} lately.`}
              </span>
            </li>
          ))}
        </ol>
      )}
      {leftOut.length > 0 && (
        <ul className="grid gap-2" aria-label="Left out">
          {leftOut.map((model) => (
            <li key={model.id}>
              <code className="text-muted line-through">{model.id}</code> <Badge>left out</Badge>
              <span className="text-muted block text-xs">{model.why}</span>
            </li>
          ))}
        </ul>
      )}
      {not_shown > 0 && (
        <p className="text-muted text-xs">
          {not_shown} more {not_shown === 1 ? "model is" : "models are"} not shown, because the route belongs to another
          team.
        </p>
      )}
    </>
  );
}
