"use server";

import { askGateway } from "@/gateway/ask";
import { findTrace } from "@/gateway/find-trace";
import { currentSession } from "@/session/current";
import { duration } from "@/words/numbers";
import type { KindOfModel } from "@/words/providers";
import { judgeAttempt } from "@/words/traces";

export type Result = { isGood: boolean; text: string };

const LONGEST_WAIT = 60_000;

const SHORT_QUESTIONS = {
  chat: {
    address: "/v1/chat/completions",
    question: { max_tokens: 16, messages: [{ role: "user" as const, content: "Say OK." }] },
  },
  embedding: { address: "/v1/embeddings", question: { input: "A test." } },
  rerank: { address: "/v1/rerank", question: { query: "Is it a test?", documents: ["A test.", "Rice."] } },
  moderation: { address: "/v1/moderations", question: { input: "A test." } },
};

/**
 * One short question to one model. The gateway asks another model if this one fails, so that no caller notices. Here
 * that would hide what somebody wants to know: did this model answer, and if not, why?
 */
export async function testConnection(team: string, model: string, kind: KindOfModel): Promise<Result> {
  const begin = performance.now();
  const { address, question } = SHORT_QUESTIONS[kind];
  let answer: Response;
  const session = await currentSession();
  try {
    answer = await askGateway(session, team, { model, ...question }, AbortSignal.timeout(LONGEST_WAIT), {}, address);
  } catch {
    return { isGood: false, text: "The gateway did not answer." };
  }
  const took = duration(performance.now() - begin);
  const body = await answer.json().catch(() => null);
  const servedBy = answer.headers.get("x-tomato-model");
  if (answer.ok && servedBy === model) return { isGood: true, text: `It answered in ${took}.` };

  const why = await findReason(team, answer.headers.get("x-request-id"), model);
  if (answer.ok) return { isGood: false, text: `${why ?? "It did not answer."} ${servedBy} answered in its place.` };
  return { isGood: false, text: why ?? body?.error?.message ?? `The gateway said ${answer.status}.` };
}

/** What happened to this model. */
async function findReason(team: string, request: string | null, model: string): Promise<string | null> {
  const trace = request && (await findTrace(team, request));
  const attempt = trace && trace.attempts.find((one) => one.model === model);
  if (!attempt) return null;
  const status = attempt.status_code ? ` (${attempt.status_code})` : "";
  return `It did not answer: ${judgeAttempt(attempt).word}${status}.`;
}
