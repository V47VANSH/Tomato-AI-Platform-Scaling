/** The messages of a kept request and its answer, to read them one after the other. */

export type Message = { who: string; words: string };

const NAMES: Record<string, string> = {
  system: "Instructions",
  developer: "Instructions",
  user: "Question",
  assistant: "Answer",
  tool: "Result of a tool",
};

/** Both come from outside: a caller can send anything. So nothing about their form is taken for granted. */
export function readMessages({ request, response }: { request?: unknown; response?: unknown }): Message[] {
  const asked = list(field(request, "messages")).map(readMessage);
  const answered = list(field(response, "choices")).map((choice) => readMessage(field(choice, "message")));
  return [...asked, ...answered].filter((message) => message !== null);
}

function readMessage(message: unknown): Message | null {
  if (typeof message !== "object" || message === null) return null;
  const role = String(field(message, "role") ?? "assistant");
  const words = [readContent(field(message, "content")), ...list(field(message, "tool_calls")).map(readToolCall)];
  return { who: NAMES[role] ?? role, words: words.filter(Boolean).join("\n\n") || "(no text)" };
}

/** A text, or a list of parts: [{"type": "text", "text": "..."}, {"type": "image_url", ...}] */
function readContent(content: unknown): string {
  if (typeof content === "string") return content;
  return list(content)
    .map((part) => {
      const text = field(part, "text");
      return typeof text === "string" ? text : `(${String(field(part, "type") ?? "something else")})`;
    })
    .join("\n");
}

function readToolCall(call: unknown): string {
  const tool = field(call, "function");
  return `wants to use ${String(field(tool, "name"))} with ${String(field(tool, "arguments"))}`;
}

function field(value: unknown, name: string): unknown {
  return typeof value === "object" && value !== null ? (value as Record<string, unknown>)[name] : undefined;
}

function list(value: unknown): unknown[] {
  return Array.isArray(value) ? value : [];
}
