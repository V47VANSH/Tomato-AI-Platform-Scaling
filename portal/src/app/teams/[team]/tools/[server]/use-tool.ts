"use server";

import { askGateway } from "@/gateway/ask";
import { currentSession } from "@/session/current";

export type Result = { isGood: boolean; text: string };

const LONGEST_WAIT = 90_000; // the gateway itself waits 60 seconds for a server

/** What the gateway for tools answers: a result, a mistake in the call, or a refusal at the door. */
type Answer = {
  result?: { content?: { type: string; text?: string }[]; structuredContent?: unknown; isError?: boolean };
  error?: { message?: string };
};

export async function tryTool(team: string, server: string, tool: string, typed: string): Promise<Result> {
  const values = readObject(typed);
  if (!values) return { isGood: false, text: 'The values are not a JSON object, like {"order_id": "TF-1"}.' };
  const session = await currentSession();
  const call = { jsonrpc: "2.0" as const, id: 1, method: "tools/call", params: { name: tool, arguments: values } };
  const headers = { Accept: "application/json, text/event-stream" };
  let answer: Answer | null;
  try {
    const response = await askGateway(
      session,
      team,
      call,
      AbortSignal.timeout(LONGEST_WAIT),
      headers,
      `/mcp/${encodeURIComponent(server)}`,
    );
    answer = await response.json();
  } catch {
    return { isGood: false, text: "The gateway did not answer." };
  }
  if (!answer?.result) return { isGood: false, text: answer?.error?.message ?? "The gateway did not say why." };
  const { content = [], structuredContent, isError } = answer.result;
  const texts = content.map((part) => part.text ?? `(${part.type})`);
  if (texts.length === 0 && structuredContent) texts.push(JSON.stringify(structuredContent, null, 2));
  return { isGood: !isError, text: texts.join("\n") || "It said nothing." };
}

function readObject(typed: string): Record<string, unknown> | null {
  try {
    const value: unknown = JSON.parse(typed || "{}");
    return typeof value === "object" && value !== null && !Array.isArray(value) ? { ...value } : null;
  } catch {
    return null;
  }
}
