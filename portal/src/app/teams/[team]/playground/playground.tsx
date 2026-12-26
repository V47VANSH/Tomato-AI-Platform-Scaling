"use client";

import { type FormEvent, type KeyboardEvent, useState } from "react";

import { AnswerFacts } from "@/app/teams/[team]/playground/answer-facts";
import { Code } from "@/app/teams/[team]/playground/code";
import { type Settings, type Turn, writeQuestion } from "@/app/teams/[team]/playground/messages";
import { useConversation } from "@/app/teams/[team]/playground/use-conversation";
import { Button } from "@/components/button";
import { Card } from "@/components/card";
import { Choice, Field, TextArea } from "@/components/field";
import { Notice } from "@/components/notice";
import type { Question } from "@/gateway/ask";

type Parts = {
  team: string;
  conversation: string; // the gateway keeps a conversation with one model by this name
  routes: string[];
  models: string[];
  first: string; // the route or model that is chosen at the beginning
  gateway: string;
};

const EXAMPLE = "Where is my order?";

export function Playground({ team, conversation, routes, models, first, gateway }: Parts) {
  const { turns, isAsking, ask, stop, clear } = useConversation(team, conversation);
  const [text, setText] = useState("");
  const [settings, setSettings] = useState<Settings>({ model: first, system: "" });
  const [lastQuestion, setLastQuestion] = useState<Question>();
  const change = (values: Partial<Settings>) => setSettings({ ...settings, ...values });

  function send(event: FormEvent) {
    event.preventDefault();
    if (isAsking || !text.trim()) return;
    const question = writeQuestion(settings, turns, text);
    setLastQuestion(question);
    setText("");
    void ask(text, question);
  }

  return (
    <form onSubmit={send} className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_20rem]">
      <div className="grid min-w-0 gap-4">
        <Card
          title="Conversation"
          actions={
            turns.length > 0 && (
              <Button isSmall look="quiet" onClick={clear} disabled={isAsking}>
                Begin a new one
              </Button>
            )
          }
        >
          <div className="grid gap-6">
            <div role="log" aria-label="Conversation" aria-busy={isAsking} className="grid gap-6">
              {turns.length === 0 && (
                <p className="text-muted">
                  The answer appears here, with its time and its cost. It goes the same way as the requests of your
                  applications: the same guardrails, routes and budget.
                </p>
              )}
              {turns.map((turn) => (
                <Exchange key={turn.key} team={team} turn={turn} />
              ))}
            </div>
            <div className="grid gap-3">
              <TextArea
                label="Your message"
                rows={3}
                value={text}
                onChange={(event) => setText(event.target.value)}
                onKeyDown={sendWithEnter}
                placeholder={EXAMPLE}
                hint="Enter sends it. Shift and Enter begin a new line."
              />
              <div className="flex justify-end gap-2">
                {isAsking && <Button onClick={stop}>Stop</Button>}
                <Button type="submit" look="main" disabled={isAsking || !text.trim()}>
                  Send
                </Button>
              </div>
            </div>
          </div>
        </Card>
        <Code gateway={gateway} question={lastQuestion ?? writeQuestion(settings, [], text.trim() || EXAMPLE)} />
      </div>

      <Card title="Settings">
        <div className="grid gap-4">
          <Choice
            label="Model or virtual model"
            value={settings.model}
            onChange={(event) => change({ model: event.target.value })}
            hint="“auto” is the virtual model that this team has chosen for callers that name none."
          >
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
          <TextArea
            label="Instructions"
            rows={4}
            value={settings.system}
            onChange={(event) => change({ system: event.target.value })}
            placeholder="You help customers of a food delivery. Answer in two sentences."
            hint="The model reads them before every message."
          />
          <Field
            label="Temperature"
            type="number"
            min={0}
            max={2}
            step={0.1}
            onChange={(event) => change({ temperature: numberOrNone(event.target.value) })}
            hint="0: always nearly the same answer. Higher: more surprising. Empty: as the model does it."
          />
          <Field
            label="Longest answer, in tokens"
            type="number"
            min={1}
            step={1}
            onChange={(event) => change({ max_tokens: numberOrNone(event.target.value) })}
            hint="Empty: no limit of ours."
          />
        </div>
      </Card>
    </form>
  );
}

function Exchange({ team, turn }: { team: string; turn: Turn }) {
  const { question, words, state, problem, requestId } = turn;
  return (
    <div className="grid gap-3">
      <div className="bg-raised ml-auto max-w-[85%] rounded-xl px-3.5 py-2.5">
        <p className="sr-only">You asked:</p>
        <p className="break-words whitespace-pre-wrap">{question}</p>
      </div>
      <div className="grid max-w-[85%] gap-2">
        <p className="sr-only">The model answered:</p>
        {state === "asked" && <p className="text-muted animate-pulse">Waiting for the first word …</p>}
        {words && <p className="break-words whitespace-pre-wrap">{words}</p>}
        {state === "whole" && !words && <p className="text-muted">The answer has no text.</p>}
        {state === "stopped" && <p className="text-muted text-xs">Stopped. The model was told to stop too.</p>}
        {state === "failed" && <Notice kind="bad">{problem}</Notice>}
        {requestId && state !== "asked" && state !== "writing" && <AnswerFacts team={team} request={requestId} />}
      </div>
    </div>
  );
}

function sendWithEnter(event: KeyboardEvent<HTMLTextAreaElement>) {
  // "isComposing": somebody is choosing a letter of Hindi or Chinese, and Enter only confirms it.
  if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing) return;
  event.preventDefault();
  event.currentTarget.form?.requestSubmit();
}

function numberOrNone(text: string): number | undefined {
  return text === "" ? undefined : Number(text);
}
