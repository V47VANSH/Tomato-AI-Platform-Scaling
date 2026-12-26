import { CheckBox, Field, TextArea } from "@/components/field";
import type { RuleTexts } from "@/words/route-rules";

type Parts = {
  model: string; // its name
  texts: RuleTexts;
  onChange: (change: Partial<RuleTexts>) => void;
};

/** The rules for one model of a route. All fields may stay empty. */
export function RuleFields({ model, texts, onChange }: Parts) {
  const isUsed = Object.values(texts).some(Boolean);
  const bind = (name: keyof RuleTexts) => ({
    value: String(texts[name]),
    onChange: ({ target }: { target: { value: string } }) => onChange({ [name]: target.value }),
  });
  return (
    <details className="border-line rounded-lg border px-3 py-2" open={isUsed}>
      <summary className="cursor-pointer text-xs">
        Rules for {model} {!isUsed && <span className="text-muted">(as usual)</span>}
      </summary>
      <div className="grid gap-3 pt-3 pb-1">
        <TextArea
          label="Only for these requests"
          rows={2}
          placeholder={"application = refund-agent\nregion = south, west"}
          hint="One condition in each line, and all must hold. “application” and “environment” belong to the key, every other name is a label that the caller sends."
          {...bind("onlyFor")}
        />
        <CheckBox
          label="Never a stand-in"
          hint="It is asked only as the first choice, and not when another model fails."
          checked={texts.isNeverStandIn}
          onChange={(event) => onChange({ isNeverStandIn: event.target.checked })}
        />
        <div className="grid gap-3 sm:grid-cols-3">
          <Field label="Tries" inputMode="numeric" placeholder="2" {...bind("tries")} />
          <Field label="Pause (ms)" inputMode="numeric" placeholder="100–300" {...bind("pause")} />
          <Field label="First word (ms)" inputMode="numeric" placeholder="10000" {...bind("firstWord")} />
        </div>
        <Field
          label="Also go on after these errors"
          placeholder="400, 422"
          hint="These usually go back to the caller, because the request itself is wrong. All others go on to the next model anyway."
          {...bind("goOnAfter")}
        />
        <TextArea
          label="Settings"
          rows={2}
          placeholder={"temperature = 0.2\nmax_tokens = 500"}
          hint="They take the place of what the caller wrote."
          {...bind("settings")}
        />
        <TextArea
          label="Headers"
          rows={2}
          placeholder="X-Region: south"
          hint="Sent along to the provider. Whoever sees this virtual model sees them, so no keys: those belong to the provider account."
          {...bind("headers")}
        />
      </div>
    </details>
  );
}
