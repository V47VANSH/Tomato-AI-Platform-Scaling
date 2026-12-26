"use client";

import { ArrowDown, ArrowUp, X } from "lucide-react";
import { useId, useRef, useState } from "react";

import { RuleFields } from "@/app/teams/[team]/routes/rule-fields";
import { STRATEGIES, type Strategy } from "@/app/teams/[team]/routes/strategies";
import { Button } from "@/components/button";
import { CheckBox, Choice, Field } from "@/components/field";
import type { Model, Route } from "@/control-plane/schema";
import { MODEL_KINDS } from "@/words/providers";
import { NO_RULES, type RuleTexts, writeRules } from "@/words/route-rules";

const MOST_TARGETS = 10;

type Line = { key: number; model: string; weight: string; rules: RuleTexts }; // weight and rules as they were typed

/** The strategy of a route and its models, in the order of the fallback. Lines can be added, moved and removed. */
export function TargetFields({ models, route, mayCopy }: { models: Model[]; route?: Route; mayCopy: boolean }) {
  const [strategy, setStrategy] = useState<Strategy>(route?.strategy ?? "cheapest");
  const [lines, setLines] = useState<Line[]>(() => firstLines(models, route));
  const nextKey = useRef(lines.length);
  const hint = useId();
  const isWeighted = strategy === "weighted";
  const isFree = (model: Model) => !lines.some((line) => line.model === model.id);
  // All models of a route are of one kind. The first one decides, as long as it is alone.
  const kind = models.find((model) => model.id === lines[0]?.model)?.kind;
  const rest = models.filter((model) => isFree(model) && model.kind === kind);
  const others = lines.length === 1 ? models.filter(isFree) : rest;

  const change = (key: number, values: Partial<Line>) =>
    setLines(lines.map((line) => (line.key === key ? { ...line, ...values } : line)));
  const swap = (one: number, other: number) =>
    setLines(lines.map((line, place) => (place === one ? lines[other]! : place === other ? lines[one]! : line)));
  const add = () => setLines([...lines, { key: nextKey.current++, model: rest[0]!.id, weight: "1", rules: NO_RULES }]);

  return (
    <>
      <Choice
        label="Who is asked first"
        name="strategy"
        value={strategy}
        onChange={(event) => setStrategy(event.target.value as Strategy)}
        hint={STRATEGIES[strategy].meaning}
      >
        {Object.entries(STRATEGIES).map(([value, { name }]) => (
          <option key={value} value={value}>
            {name}
          </option>
        ))}
      </Choice>
      <fieldset className="grid gap-2" aria-describedby={hint}>
        <legend className="mb-1.5 font-medium">Models</legend>
        <p id={hint} className="text-muted -mt-1 text-xs">
          {isWeighted ? "Weight 0: only if all others fail." : "Where two are equal, the upper one is asked first."}
        </p>
        <ol className="grid gap-2">
          {lines.map((line, place) => (
            <li key={line.key} className="grid gap-1.5">
              <div className="flex items-center gap-1.5">
                <select
                  name="model"
                  aria-label={`Model ${place + 1}`}
                  value={line.model}
                  onChange={(event) => change(line.key, { model: event.target.value })}
                  className="border-line bg-surface h-9 min-w-0 flex-1 rounded-lg border px-3 pr-8 text-sm"
                >
                  {models
                    .filter((model) => model.id === line.model || others.includes(model))
                    .map((model) => (
                      <option key={model.id} value={model.id}>
                        {model.kind === "chat" ? model.name : `${model.name} (${MODEL_KINDS[model.kind].name})`}
                      </option>
                    ))}
                </select>
                {isWeighted && (
                  <input
                    name="weight"
                    aria-label={`Weight of model ${place + 1}`}
                    inputMode="numeric"
                    value={line.weight}
                    onChange={(event) => change(line.key, { weight: event.target.value })}
                    className="border-line bg-surface h-9 w-16 rounded-lg border px-3 text-right text-sm"
                  />
                )}
                <Button look="quiet" isSmall disabled={place === 0} onClick={() => swap(place, place - 1)}>
                  <ArrowUp className="size-4" aria-label={`Move model ${place + 1} up`} />
                </Button>
                <Button
                  look="quiet"
                  isSmall
                  disabled={place === lines.length - 1}
                  onClick={() => swap(place, place + 1)}
                >
                  <ArrowDown className="size-4" aria-label={`Move model ${place + 1} down`} />
                </Button>
                <Button
                  look="quiet"
                  isSmall
                  disabled={lines.length === 1}
                  onClick={() => setLines(lines.filter((one) => one !== line))}
                >
                  <X className="size-4" aria-label={`Remove model ${place + 1}`} />
                </Button>
              </div>
              <RuleFields
                model={models.find((model) => model.id === line.model)?.name ?? "this model"}
                texts={line.rules}
                onChange={(texts) => change(line.key, { rules: { ...line.rules, ...texts } })}
              />
              <input type="hidden" name="rules" value={JSON.stringify(line.rules)} />
            </li>
          ))}
        </ol>
        {rest.length > 0 && lines.length < MOST_TARGETS && (
          <Button isSmall className="w-fit" onClick={add}>
            Add a model
          </Button>
        )}
      </fieldset>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field
          label="A conversation stays with its model (minutes)"
          name="keeps_minutes"
          inputMode="numeric"
          defaultValue={route?.keeps_model_s ? Math.ceil(route.keeps_model_s / 60) : ""}
          placeholder="it does not"
          hint="60 at most. For callers who name the conversation in X-Tomato-Session. Answers stay alike, and the provider’s cache helps."
        />
        <Field
          label="A model moves to the end if slower than (ms)"
          name="slow_after_ms"
          inputMode="numeric"
          defaultValue={route?.slow_after_ms || ""}
          placeholder="none does"
          hint="Time to the first word in its latest answers. After five minutes it gets a new chance."
        />
      </div>
      <CheckBox
        label="Answers are personal"
        name="is_personal"
        defaultChecked={route?.is_personal ?? false}
        hint="They depend on who asks. Then no answer is kept in the cache for the next one."
      />
      {mayCopy && kind === "chat" && (
        <CopyFields models={models.filter((model) => isFree(model) && model.kind === "chat")} route={route} />
      )}
    </>
  );
}

/** A model that is not in the route yet can answer some real questions too, without anybody noticing. */
function CopyFields({ models, route }: { models: Model[]; route?: Route }) {
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      <Choice
        label="Try another model with copies"
        name="shadow_model"
        defaultValue={route?.shadow?.model_id ?? ""}
        hint="It gets a request after its caller has the answer. Its answers are only for the report of this virtual model, and your team pays for them."
      >
        <option value="">No copies</option>
        {models.map((model) => (
          <option key={model.id} value={model.id}>
            {model.name}
          </option>
        ))}
      </Choice>
      <Field
        label="Of 100 requests, copy"
        name="shadow_percent"
        inputMode="numeric"
        defaultValue={route?.shadow?.percent ?? 10}
      />
    </div>
  );
}

/** Models that were switched off meanwhile are left out: the control plane would refuse them. */
function firstLines(models: Model[], route: Route | undefined): Line[] {
  const known = route?.targets.filter((target) => models.some((model) => model.id === target.model_id)) ?? [];
  if (known.length === 0)
    return models.slice(0, 1).map((model) => ({ key: 0, model: model.id, weight: "1", rules: NO_RULES }));
  return known.map((target, key) => ({
    key,
    model: target.model_id,
    weight: String(target.weight),
    rules: writeRules(target.rules),
  }));
}
