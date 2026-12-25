/** Code that asks the gateway the same question. It needs nothing of ours but an address and a key. */

import type { Question } from "@/gateway/ask";

export const LANGUAGES = ["curl", "Python", "JavaScript"] as const;
export type Language = (typeof LANGUAGES)[number];

export function writeCode(language: Language, gateway: string, question: Question): string {
  return WRITERS[language](gateway, question);
}

// A text in the form of JSON is also a text in Python and in JavaScript, with all its quotes and line breaks.
const quote = (value: unknown) => JSON.stringify(value);

const WRITERS: Record<Language, (gateway: string, question: Question) => string> = {
  curl: (gateway, question) =>
    [
      `curl ${gateway}/v1/chat/completions \\`,
      `  -H "Authorization: Bearer $TOMATO_API_KEY" \\`,
      `  -H "Content-Type: application/json" \\`,
      `  -d '${JSON.stringify(question, null, 2).replaceAll("'", `'\\''`)}'`, // it's  ->  it'\''s
    ].join("\n"),

  Python: (gateway, { model, messages, temperature, max_tokens }) =>
    [
      "import os",
      "",
      "from openai import OpenAI  # pip install openai",
      "",
      `client = OpenAI(base_url=${quote(`${gateway}/v1`)}, api_key=os.environ["TOMATO_API_KEY"])`,
      "answer = client.chat.completions.create(",
      `    model=${quote(model)},`,
      "    messages=[",
      ...messages.map(({ role, content }) => `        {"role": ${quote(role)}, "content": ${quote(content)}},`),
      "    ],",
      ...(temperature === undefined ? [] : [`    temperature=${temperature},`]),
      ...(max_tokens === undefined ? [] : [`    max_tokens=${max_tokens},`]),
      ")",
      "print(answer.choices[0].message.content)",
    ].join("\n"),

  JavaScript: (gateway, question) =>
    [
      `const answer = await fetch(${quote(`${gateway}/v1/chat/completions`)}, {`,
      '  method: "POST",',
      '  headers: { Authorization: `Bearer ${process.env.TOMATO_API_KEY}`, "Content-Type": "application/json" },',
      `  body: JSON.stringify(${JSON.stringify(question, null, 2).replaceAll("\n", "\n  ")}),`,
      "});",
      "const { choices } = await answer.json();",
      "console.log(choices[0].message.content);",
    ].join("\n"),
};
