"use client";

import { type FormEvent, useState } from "react";

import { AnswerFacts } from "@/app/teams/[team]/playground/answer-facts";
import { useConversation } from "@/app/teams/[team]/playground/use-conversation";
import { Button } from "@/components/button";
import { Card } from "@/components/card";
import { Choice, Field, TextArea } from "@/components/field";
import { Notice } from "@/components/notice";
import type { PromptVersion } from "@/control-plane/schema";

type Parts = { team: string; prompt: string; version: PromptVersion; models: string[] };

/** The version that is shown, asked through the real gateway. It needs no label for that. */
export function Try({ team, prompt, version, models }: Parts) {
  const { turns, isAsking, ask, stop } = useConversation(team, `prompt-${version.id}`);
  const [values, setValues] = useState<Record<string, string>>({});
  const [message, setMessage] = useState("");
  const [model, setModel] = useState("auto");
  const last = turns.at(-1);

  function send(event: FormEvent) {
    event.preventDefault();
    const messages = message.trim() ? [{ role: "user" as const, content: message.trim() }] : [];
    const said = Object.entries(values).filter(([, value]) => value !== ""); // empty: the usual value counts
    const tomato = { prompt: { name: prompt, version: version.number, variables: Object.fromEntries(said) } };
    void ask(message, { model, messages, tomato });
  }

  return (
    <Card title={`Try version ${version.number}`} about="Nobody else gets it by that. This team pays for the answer.">
      <form onSubmit={send} className="grid gap-4">
        {version.variables.length > 0 && (
          <div className="grid gap-4 sm:grid-cols-2">
            {version.variables.map(({ name, usual }) => (
              <Field
                key={name}
                label={name}
                placeholder={usual ?? undefined}
                required={usual === null}
                onChange={(event) => setValues({ ...values, [name]: event.target.value })}
              />
            ))}
          </div>
        )}
        <TextArea
          label="What the user writes"
          rows={2}
          value={message}
          onChange={(event) => setMessage(event.target.value)}
          hint="It comes after the prompt. Can stay empty if the prompt has everything."
        />
        <div className="flex flex-wrap items-end justify-between gap-3">
          <Choice label="Model or virtual model" value={model} onChange={(event) => setModel(event.target.value)}>
            <option value="auto">{version.model ? `auto: ${version.model}, as the prompt says` : "auto"}</option>
            {models.map((name) => (
              <option key={name}>{name}</option>
            ))}
          </Choice>
          {isAsking ? (
            <Button onClick={stop}>Stop</Button>
          ) : (
            <Button type="submit" look="main">
              Try it
            </Button>
          )}
        </div>
      </form>
      <div role="log" aria-label="Answer" aria-busy={isAsking} className="mt-5 grid gap-2 empty:mt-0">
        {last?.state === "asked" && <p className="text-muted animate-pulse">Waiting for the first word …</p>}
        {last?.words && <p className="bg-raised rounded-lg p-3 break-words whitespace-pre-wrap">{last.words}</p>}
        {last?.state === "failed" && <Notice kind="bad">{last.problem}</Notice>}
        {last?.requestId && (last.state === "whole" || last.state === "failed") && (
          <AnswerFacts key={last.key} team={team} request={last.requestId} />
        )}
      </div>
    </Card>
  );
}
