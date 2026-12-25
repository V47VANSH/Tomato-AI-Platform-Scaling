"use server";

import { change, type Outcome } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { text } from "@/words/form-values";

function readSkill(form: FormData) {
  return {
    description: text(form, "description"),
    content: text(form, "content"),
    enabled: form.has("enabled"),
  };
}

export async function addSkill(team_id: string, _: Outcome, form: FormData): Promise<Outcome> {
  const body = { ...readSkill(form), name: text(form, "name") };
  return change((await controlPlane()).POST("/api/teams/{team_id}/skills", { params: { path: { team_id } }, body }));
}

type OneSkill = { team_id: string; skill_id: string };

export async function changeSkill(path: OneSkill, _: Outcome, form: FormData): Promise<Outcome> {
  const body = readSkill(form);
  return change((await controlPlane()).PUT("/api/teams/{team_id}/skills/{skill_id}", { params: { path }, body }));
}

export async function removeSkill(path: OneSkill): Promise<Outcome> {
  return change((await controlPlane()).DELETE("/api/teams/{team_id}/skills/{skill_id}", { params: { path } }));
}
