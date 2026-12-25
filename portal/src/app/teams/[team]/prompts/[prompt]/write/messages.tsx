"use client";

import { useState } from "react";

import { Button } from "@/components/button";
import { Card } from "@/components/card";
import { Choice, Field, TextArea } from "@/components/field";
import type { PromptMessage, PromptVariable } from "@/control-plane/schema";
import { findVariables, ROLES } from "@/words/prompts";

const EXAMPLE = `You answer {{customer}} about a refund.

1. Say sorry once.
2. Say how much comes back, and when.`;

type Parts = { first?: PromptMessage[]; usual?: PromptVariable[] };

/** The messages, and a field for each variable that is found in them while somebody writes. */
export function Messages({ first = [{ role: "system", content: "" }], usual = [] }: Parts) {
  const [messages, setMessages] = useState(first.map((message, key) => ({ ...message, key })));
  const variables = findVariables(messages.map((message) => message.content));
  const usualOf = (name: string) => usual.find((variable) => variable.name === name)?.usual ?? undefined;

  const change = (key: number, values: Partial<PromptMessage>) =>
    setMessages(messages.map((message) => (message.key === key ? { ...message, ...values } : message)));
  const add = () => {
    const key = Math.max(...messages.map((message) => message.key)) + 1;
    setMessages([...messages, { key, role: messages.at(-1)?.role === "user" ? "assistant" : "user", content: "" }]);
  };

  return (
    <>
      <Card
        title="The text"
        about="Usually only instructions. Questions with their answers after them are examples that the model follows."
        actions={
          messages.length < 50 && (
            <Button isSmall onClick={add}>
              Add a message
            </Button>
          )
        }
      >
        <div className="grid gap-6">
          {messages.map(({ key, role, content }, place) => (
            <div key={key} role="group" aria-label={`Message ${place + 1}`} className="grid gap-3">
              <div className="flex items-end justify-between gap-3">
                <Choice
                  label="Who says it"
                  name="role"
                  value={role}
                  onChange={(event) => change(key, { role: event.target.value as PromptMessage["role"] })}
                >
                  {Object.entries(ROLES).map(([value, name]) => (
                    <option key={value} value={value}>
                      {name}
                    </option>
                  ))}
                </Choice>
                {messages.length > 1 && (
                  <Button
                    look="danger"
                    aria-label={`Remove message ${place + 1}`}
                    onClick={() => setMessages(messages.filter((message) => message.key !== key))}
                  >
                    Remove
                  </Button>
                )}
              </div>
              <TextArea
                label="Text"
                name="content"
                rows={role === "system" ? 10 : 3}
                maxLength={50_000}
                value={content}
                onChange={(event) => change(key, { content: event.target.value })}
                placeholder={role === "system" ? EXAMPLE : undefined}
                hint="A word between two braces, like {{customer}}, is a variable. The program says what it is."
                required
              />
            </div>
          ))}
        </div>
      </Card>
      {variables.length > 0 && (
        <Card
          title="Variables"
          about="What each one is if a program does not say it. Empty: every program has to say it, or it is refused."
        >
          <div className="grid gap-4 sm:grid-cols-2">
            {variables.map((name) => (
              <Field key={name} label={name} name={`usual.${name}`} maxLength={5000} defaultValue={usualOf(name)} />
            ))}
          </div>
        </Card>
      )}
    </>
  );
}
