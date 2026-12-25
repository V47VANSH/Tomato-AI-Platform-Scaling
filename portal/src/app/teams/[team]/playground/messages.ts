import type { Question } from "@/gateway/ask";

/** One question and what came back. */
export type Turn = {
  key: number;
  question: string;
  words: string; // the answer, as far as it has come
  state: "asked" | "writing" | "whole" | "stopped" | "failed";
  problem?: string; // why it failed
  servedBy?: string; // the model that answered
  requestId?: string;
};

export type Settings = Pick<Question, "model" | "temperature" | "max_tokens"> & { system: string };

/** The next question as the gateway takes it, with everything that was said before. */
export function writeQuestion({ system, ...settings }: Settings, before: Turn[], text: string): Question {
  const said = before.filter((turn) => turn.words); // a question without any answer would only confuse the model
  return {
    model: settings.model,
    messages: [
      ...(system ? [{ role: "system" as const, content: system }] : []),
      ...said.flatMap(({ question, words }) => [
        { role: "user" as const, content: question },
        { role: "assistant" as const, content: words },
      ]),
      { role: "user", content: text },
    ],
    temperature: settings.temperature,
    max_tokens: settings.max_tokens,
  };
}
