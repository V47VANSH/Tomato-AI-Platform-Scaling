"use client";

import { X } from "lucide-react";
import { useRef, useState } from "react";

import { Button } from "@/components/button";
import { Choice, Field, TextArea } from "@/components/field";
import type { GuardrailCheck } from "@/control-plane/schema";
import { ACTIONS, CHECKS, type CheckKind, type CheckTexts, NEW_CHECK, writeCheck } from "@/words/checks";

const MOST_CHECKS = 20;

/** A model or a web service that can do a check. */
export type Askable = { id: string; name: string; kind: string };

/** The checks of a group. Lines can be added and removed. */
export function CheckFields({ checks, askable }: { checks: GuardrailCheck[]; askable: Askable[] }) {
  const [lines, setLines] = useState(() =>
    (checks.length > 0 ? checks.map(writeCheck) : [NEW_CHECK]).map((texts, key) => ({ key, texts })),
  );
  const nextKey = useRef(lines.length);
  const change = (key: number, texts: Partial<CheckTexts>) =>
    setLines(lines.map((line) => (line.key === key ? { ...line, texts: { ...line.texts, ...texts } } : line)));

  return (
    <fieldset className="grid gap-2">
      <legend className="mb-1.5 font-medium">Checks</legend>
      <ol className="grid gap-2">
        {lines.map(({ key, texts }, place) => (
          <li key={key} className="border-line grid gap-3 rounded-lg border p-3">
            <CheckField number={place + 1} texts={texts} askable={askable} onChange={(values) => change(key, values)} />
            {lines.length > 1 && (
              <Button isSmall look="quiet" onClick={() => setLines(lines.filter((line) => line.key !== key))}>
                <X className="size-4" aria-hidden="true" /> Remove check {place + 1}
              </Button>
            )}
            <input type="hidden" name="check" value={JSON.stringify(texts)} />
          </li>
        ))}
      </ol>
      {lines.length < MOST_CHECKS && (
        <Button
          isSmall
          className="w-fit"
          onClick={() => setLines([...lines, { key: nextKey.current++, texts: NEW_CHECK }])}
        >
          Add a check
        </Button>
      )}
    </fieldset>
  );
}

type Parts = {
  number: number;
  texts: CheckTexts;
  askable: Askable[];
  onChange: (texts: Partial<CheckTexts>) => void;
};

function CheckField({ number, texts, askable, onChange }: Parts) {
  const meaning = CHECKS[texts.kind];
  const canHide = meaning.canHide ?? false;
  return (
    <>
      <div className="grid gap-3 sm:grid-cols-2">
        <Choice
          label={`Check ${number}: look for`}
          value={texts.kind}
          onChange={({ target }) => onChange({ ...NEW_CHECK, kind: target.value as CheckKind })}
          hint={meaning.about}
        >
          {Object.entries(CHECKS).map(([kind, { name }]) => (
            <option key={kind} value={kind}>
              {name}
            </option>
          ))}
        </Choice>
        <Choice
          label="If it finds something"
          value={texts.when_found}
          onChange={({ target }) => onChange({ when_found: target.value as CheckTexts["when_found"] })}
          hint={canHide ? undefined : "It looks at a text as a whole, so it cannot hide a part of it."}
        >
          {Object.entries(ACTIONS)
            .filter(([action]) => canHide || action !== "hide")
            .map(([action, name]) => (
              <option key={action} value={action}>
                {name}
              </option>
            ))}
        </Choice>
      </div>
      {meaning.asks && (
        <div className="grid gap-3 sm:grid-cols-2">
          <Choice
            label="Who does the check"
            value={texts.model_id}
            onChange={({ target }) => onChange({ model_id: target.value })}
            hint={
              meaning.asks === "service"
                ? "Add it under “Provider accounts” as a web service, with a call like POST /check."
                : "Moderation models that this team may use."
            }
          >
            <option value="">Please choose</option>
            {askable
              .filter(({ kind }) => kind === meaning.asks)
              .map(({ id, name }) => (
                <option key={id} value={id}>
                  {name}
                </option>
              ))}
          </Choice>
          <Choice
            label="If it does not answer"
            value={texts.if_it_fails}
            onChange={({ target }) => onChange({ if_it_fails: target.value as CheckTexts["if_it_fails"] })}
          >
            <option value="refuse">Refuse the text</option>
            <option value="pass">Let it pass, and write it down</option>
          </Choice>
        </div>
      )}
      {meaning.values && (
        <TextArea
          label={meaning.values.label}
          rows={3}
          placeholder={meaning.values.example}
          hint={meaning.values.hint}
          value={texts.values}
          onChange={({ target }) => onChange({ values: target.value })}
        />
      )}
      {texts.kind === "words" && (
        <TextArea
          label="Patterns"
          rows={2}
          placeholder={"EMP-\\d{4}"}
          hint="Regular expressions, one in each line. Without looking ahead or behind."
          className="font-mono"
          value={texts.patterns}
          onChange={({ target }) => onChange({ patterns: target.value })}
        />
      )}
      {texts.kind === "length" && (
        <Field
          label="Longest text (letters)"
          inputMode="numeric"
          placeholder="20,000"
          value={texts.longest}
          onChange={({ target }) => onChange({ longest: target.value })}
        />
      )}
    </>
  );
}
