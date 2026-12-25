"use server";

import { readRefusal } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import type { PastRequest } from "@/control-plane/schema";
import { askGateway } from "@/gateway/ask";
import { currentSession } from "@/session/current";
import { sumUpTrial, type Trial, type TrialResult } from "@/words/trial";
import { text } from "@/words/form-values";

export type Tried = { result: TrialResult } | { problem: string } | null;

const LONGEST_WAIT = 30_000;

/** Looks what a group would have done with the newest requests of the team. Their texts never go to the browser. */
export async function tryChecks(team_id: string, _before: Tried, form: FormData): Promise<Tried> {
  const api = await controlPlane();
  const params = { path: { team_id } };
  const groups = await api.GET("/api/teams/{team_id}/guardrail-groups", { params });
  const checks = groups.data?.find((group) => group.id === text(form, "group"))?.checks;
  if (!checks) return { problem: "Only the team that has made a group can try it." };
  const past = await api.GET("/api/teams/{team_id}/past-requests", { params });
  if (!past.data) return { problem: readRefusal(past.error).detail };

  const requests: PastRequest[] = past.data;
  const texts = requests.flatMap((request) => request.texts);
  try {
    const signal = AbortSignal.timeout(LONGEST_WAIT);
    const session = await currentSession();
    const answer = await askGateway(session, team_id, { checks, texts }, signal, {}, "/v1/guardrails/try");
    const body = await answer.json();
    if (!answer.ok) return { problem: body?.error?.message ?? `The gateway said ${answer.status}.` };
    return { result: sumUpTrial(requests, body as Trial) };
  } catch {
    return { problem: "The gateway did not answer." };
  }
}
