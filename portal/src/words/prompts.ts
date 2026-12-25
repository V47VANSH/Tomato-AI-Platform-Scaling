/** Saved prompts, in words for people, and what somebody has to know before a release. */

import type { PromptMessage, PromptVersion } from "@/control-plane/schema";

export const PRODUCTION = "production"; // the label that programs get who name none

export const ROLES: Record<PromptMessage["role"], string> = {
  system: "Instructions",
  user: "The user says",
  assistant: "The model answers",
};

const VARIABLE = /\{\{\s*([A-Za-z][A-Za-z0-9_]{0,59})\s*\}\}/g; // "Hello {{ name }}". The gateway has the same rule

/** The names between double braces, in the order in which they first appear. */
export function findVariables(texts: string[]): string[] {
  const names = texts.flatMap((text) => [...text.matchAll(VARIABLE)].map((found) => found[1]!));
  return [...new Set(names)];
}

type Variables = Pick<PromptVersion, "variables">;

/** Variables that programs do not say yet. Without them the gateway refuses the request, so a release would break these programs. */
export function newlyNeeded(next: Variables, live: Variables | undefined): string[] {
  if (!live) return [];
  const known = live.variables.map((variable) => variable.name);
  return next.variables.filter(({ name, usual }) => usual === null && !known.includes(name)).map(({ name }) => name);
}

/** A version as one text, so that two of them can be compared line by line. */
export function writeWhole({ messages, model, temperature, max_tokens, answer_schema }: PromptVersion): string {
  const settings = [
    model && `Model: ${model}`,
    temperature !== null && `Temperature: ${temperature}`,
    max_tokens !== null && `Longest answer: ${max_tokens} tokens`,
    answer_schema && `Form of the answer:\n${JSON.stringify(answer_schema, null, 2)}`,
  ];
  return [...messages.map(({ role, content }) => `${ROLES[role]}:\n${content}`), ...settings.filter(Boolean)].join(
    "\n\n",
  );
}

/** How a program uses the prompt. It names no version, so a release reaches it without a change of the program. */
export function writePromptCode(gateway: string, name: string, variables: string[]): Record<string, string> {
  const values = Object.fromEntries(variables.map((variable) => [variable, "…"]));
  const tomato = { prompt: { name, variables: values } };
  const question = { model: "auto", messages: [{ role: "user", content: "Where is my order?" }], tomato };
  return {
    Python: [
      "import os",
      "",
      "from openai import OpenAI  # pip install openai",
      "",
      `client = OpenAI(base_url="${gateway}/v1", api_key=os.environ["TOMATO_API_KEY"])`,
      "answer = client.chat.completions.create(",
      '    model="auto",',
      '    messages=[{"role": "user", "content": "Where is my order?"}],',
      `    extra_body={"tomato": ${JSON.stringify(tomato)}},`,
      ")",
      "print(answer.choices[0].message.content)",
    ].join("\n"),
    curl: [
      `curl ${gateway}/v1/chat/completions \\`,
      `  -H "Authorization: Bearer $TOMATO_API_KEY" -H "Content-Type: application/json" \\`,
      `  -d '${JSON.stringify(question, null, 2)}'`,
    ].join("\n"),
  };
}
