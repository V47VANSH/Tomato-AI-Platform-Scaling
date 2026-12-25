"use server";

import { change, type Outcome } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";

type Path = { team_id: string; request_id: string };

export async function markFalseAlarm(path: Path, policy_id: string, isWrong: boolean): Promise<Outcome> {
  const api = await controlPlane();
  const address = "/api/teams/{team_id}/requests/{request_id}/false-alarms/{policy_id}";
  const params = { path: { ...path, policy_id } };
  return change(isWrong ? api.PUT(address, { params }) : api.DELETE(address, { params }));
}
