"use server";

import { change, type Outcome } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import type { Opinion } from "@/control-plane/schema";
import { text } from "@/words/form-values";

type Path = { team_id: string; request_id: string };

export async function markFalseAlarm(path: Path, policy_id: string, isWrong: boolean): Promise<Outcome> {
  const api = await controlPlane();
  const address = "/api/teams/{team_id}/requests/{request_id}/false-alarms/{policy_id}";
  const params = { path: { ...path, policy_id } };
  return change(isWrong ? api.PUT(address, { params }) : api.DELETE(address, { params }));
}

const OPINION = "/api/teams/{team_id}/requests/{request_id}/opinion";

export async function judge(path: Path, is_good: boolean, _: Outcome, form: FormData): Promise<Outcome> {
  const reason = is_good ? null : (text(form, "reason") as Opinion["reason"]);
  return change((await controlPlane()).PUT(OPINION, { params: { path }, body: { is_good, reason } }));
}

export async function takeOpinionBack(path: Path): Promise<Outcome> {
  return change((await controlPlane()).DELETE(OPINION, { params: { path } }));
}
