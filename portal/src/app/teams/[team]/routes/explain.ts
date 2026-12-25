"use server";

import { askGateway } from "@/gateway/ask";
import { currentSession } from "@/session/current";
import { text } from "@/words/form-values";

/** What the gateway says about a request that it does not send (contracts/gateway.openapi.yaml). */
export type Explanation = {
  data_level: string;
  route: string;
  strategy: string;
  would_answer: string | null;
  models: {
    id: string;
    provider: string;
    is_asked: boolean;
    why: string;
    rests_for_ms: number;
    first_word_ms: number | null;
  }[];
  not_shown: number;
  refusal: { message: string } | null;
};

export type Explained = { explanation: Explanation } | { problem: string } | null;

const LONGEST_WAIT = 10_000;
const ANY_TOOL = { type: "function", function: { name: "anything", parameters: { type: "object" } } };

/** Asks the gateway where such a request would go. No model is asked, and it costs nothing. */
export async function explain(team: string, _before: Explained, form: FormData): Promise<Explained> {
  const labels = text(form, "labels");
  const session = text(form, "session");
  if (!/^[\x20-\x7e]*$/.test(labels + session)) {
    return { problem: "Labels and conversations have only plain letters, numbers and signs." }; // they go into headers
  }
  const headers: Record<string, string> = {};
  if (labels) headers["X-Tomato-Labels"] = labels;
  if (text(form, "data_level")) headers["X-Tomato-Data-Level"] = text(form, "data_level");
  if (session) headers["X-Tomato-Session"] = session;

  const question = {
    model: text(form, "model"),
    messages: [{ role: "user" as const, content: text(form, "question") || "Hello" }],
    ...(form.has("with_tools") && { tools: [ANY_TOOL] }),
  };
  try {
    const signal = AbortSignal.timeout(LONGEST_WAIT);
    const answer = await askGateway(await currentSession(), team, question, signal, headers, "/v1/explain");
    const body = await answer.json();
    if (!answer.ok) return { problem: body?.error?.message ?? `The gateway said ${answer.status}.` };
    return { explanation: body };
  } catch {
    return { problem: "The gateway did not answer." };
  }
}
