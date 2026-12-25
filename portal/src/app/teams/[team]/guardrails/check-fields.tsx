"use client";

import { X } from "lucide-react";
import { useRef, useState } from "react";

import { Button } from "@/components/button";
import { Choice, Field, TextArea } from "@/components/field";
import type { GuardrailCheck } from "@/control-plane/schema";
import { ACTIONS, CHECKS, type CheckKind, type CheckTexts, NEW_CHECK, writeCheck } from "@/words/checks";

const MOST_CHECKS = 20;

/** The checks of a group. Lines can be added and removed. */
export function CheckFields({ checks }: { checks: GuardrailCheck[] }) {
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
            <CheckField number={place + 1} texts={texts} onChange={(values) => change(key, values)} />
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

type Parts = { number: number; texts: CheckTexts; onChange: (texts: Partial<CheckTexts>) => void };

function CheckField({ number, texts, onChange }: Parts) {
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
