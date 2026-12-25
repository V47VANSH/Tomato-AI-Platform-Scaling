import { Card } from "@/components/card";
import { Facts } from "@/components/facts";
import type { PromptVersion } from "@/control-plane/schema";
import { compare, type Line } from "@/words/compare";
import { count } from "@/words/numbers";
import { ROLES, writeWhole } from "@/words/prompts";

/** What a version says, and what is different from the one in production. */
export function VersionText({ version, live }: { version: PromptVersion; live?: PromptVersion }) {
  const { number, messages, variables, model, temperature, max_tokens, answer_schema } = version;
  return (
    <Card title={`The text of version ${number}`}>
      <div className="grid gap-5">
        {messages.map(({ role, content }, place) => (
          <div key={place} className="grid gap-1.5">
            <h3 className="text-muted text-xs font-medium">{ROLES[role]}</h3>
            <p className="bg-raised rounded-lg p-3 break-words whitespace-pre-wrap">{content}</p>
          </div>
        ))}
        <Facts
          facts={[
            [
              "Variables",
              variables.length === 0
                ? "none"
                : variables.map(({ name, usual }) => (
                    <span key={name} className="block">
                      <code>{name}</code>
                      <span className="text-muted">
                        {usual === null ? ", every program has to say it" : `, usually “${usual}”`}
                      </span>
                    </span>
                  )),
            ],
            ["Model", model ?? "what the program asks for"],
            ["Temperature", temperature ?? "as the model does it"],
            ["Longest answer", max_tokens ? `${count(max_tokens)} tokens` : "no limit of the prompt"],
            ["Form of the answer", answer_schema ? "a JSON schema" : "free text"],
          ]}
        />
        {answer_schema && (
          <details>
            <summary>The JSON schema</summary>
            <pre className="bg-raised mt-2 overflow-x-auto rounded-lg p-3 text-xs" tabIndex={0}>
              {JSON.stringify(answer_schema, null, 2)}
            </pre>
          </details>
        )}
        {live && live.id !== version.id && (
          <Differences title={`Different from version ${live.number} in production`} before={live} after={version} />
        )}
      </div>
    </Card>
  );
}

const LOOKS: Record<Line["kind"], { sign: string; word: string; look: string }> = {
  same: { sign: " ", word: "", look: "" },
  gone: { sign: "−", word: "Gone: ", look: "bg-bad-soft text-bad" },
  new: { sign: "+", word: "New: ", look: "bg-good-soft text-good" },
};

type Two = { title: string; before: PromptVersion; after: PromptVersion };

function Differences({ title, before, after }: Two) {
  return (
    <div className="grid gap-1.5">
      <h3 className="font-medium">{title}</h3>
      <div
        role="region"
        aria-label={title}
        tabIndex={0}
        className="border-line max-h-96 overflow-auto rounded-lg border font-mono text-xs"
      >
        {compare(writeWhole(before), writeWhole(after)).map(({ kind, text }, place) => (
          <p key={place} className={`flex gap-2 px-3 py-0.5 ${LOOKS[kind].look}`}>
            <span aria-hidden="true" className="w-2 shrink-0">
              {LOOKS[kind].sign}
            </span>
            <span className="min-w-0 break-words whitespace-pre-wrap">
              {LOOKS[kind].word && <span className="sr-only">{LOOKS[kind].word}</span>}
              {text}
            </span>
          </p>
        ))}
      </div>
    </div>
  );
}
