"use server";

import { change, type Outcome } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import type { ChangeRequest } from "@/control-plane/schema";
import { text } from "@/words/form-values";

type Kind = ChangeRequest["proposal"]["kind"];

/** Each kind has its own address, because each needs another right. About access decides the team that has it to give. */
export async function decide(
  kind: Kind,
  team_id: string,
  request_id: string,
  is_approved: boolean,
  _: Outcome,
  form: FormData,
): Promise<Outcome> {
  const body = { is_approved, reason: text(form, "reason") || null };
  const params = { path: { request_id } };
  const api = await controlPlane();
  if (kind === "access") {
    const params = { path: { team_id, request_id } };
    return change(api.PUT("/api/teams/{team_id}/change-requests/access/{request_id}", { params, body }));
  }
  if (kind === "release") {
    const params = { path: { team_id, request_id } };
    return change(api.PUT("/api/teams/{team_id}/change-requests/releases/{request_id}", { params, body }));
  }
  if (kind === "budget_cap") {
    return change(api.PUT("/api/platform/change-requests/bigger-caps/{request_id}", { params, body }));
  }
  if (kind === "tool") {
    return change(api.PUT("/api/platform/change-requests/tools/{request_id}", { params, body }));
  }
  return change(api.PUT("/api/platform/change-requests/endpoints/{request_id}", { params, body }));
}

export async function withdraw(team_id: string, request_id: string): Promise<Outcome> {
  const params = { path: { team_id, request_id } };
  return change((await controlPlane()).DELETE("/api/teams/{team_id}/change-requests/{request_id}", { params }));
}
