"use server";

import { controlPlane } from "@/control-plane/client";
import type { Trace } from "@/control-plane/schema";
import { askGateway } from "@/gateway/ask";
import { currentSession } from "@/session/current";
import { duration } from "@/words/numbers";
import { judgeAttempt } from "@/words/traces";

export type Result = { isGood: boolean; text: string };

const LONGEST_WAIT = 60_000;

/**
 * One short question to one model. The gateway asks another model if this one fails, so that no caller notices. Here
 * that would hide what somebody wants to know: did this model answer, and if not, why?
 */
export async function testConnection(team: string, model: string): Promise<Result> {
  const begin = performance.now();
  const question = { model, max_tokens: 16, messages: [{ role: "user" as const, content: "Say OK." }] };
  let answer: Response;
  try {
    answer = await askGateway(await currentSession(), team, question, AbortSignal.timeout(LONGEST_WAIT));
  } catch {
    return { isGood: false, text: "The gateway did not answer." };
  }
  const took = duration(performance.now() - begin);
  const body = await answer.json().catch(() => null);
  const servedBy = answer.headers.get("x-tomato-model");
  if (answer.ok && servedBy === model) return { isGood: true, text: `It answered in ${took}.` };

  const why = await findReason(team, answer.headers.get("x-request-id"), model);
  if (answer.ok) return { isGood: false, text: `${why} ${servedBy} answered in its place.` };
  return { isGood: false, text: why ?? body?.error?.message ?? `The gateway said ${answer.status}.` };
}

/** What happened to this model. The trace of a request arrives about a second after its answer. */
async function findReason(team: string, request: string | null, model: string): Promise<string | null> {
  const trace = request && (await waitForTrace(team, request));
  const attempt = trace && trace.attempts.find((one) => one.model === model);
  if (!attempt) return null;
  const status = attempt.status_code ? ` (${attempt.status_code})` : "";
  return `It did not answer: ${judgeAttempt(attempt).word}${status}.`;
}

async function waitForTrace(team_id: string, request_id: string): Promise<Trace | null> {
  const api = await controlPlane();
  const params = { path: { team_id, request_id } };
  for (let attempt = 0; attempt < 10; attempt++) {
    const { data } = await api.GET("/api/teams/{team_id}/requests/{request_id}", { params });
    if (data) return data;
    await new Promise((resolve) => setTimeout(resolve, 500));
  }
  return null;
}
