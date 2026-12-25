"use server";

import { change, type Outcome } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import type { Guardrails } from "@/control-plane/schema";
import { text } from "@/words/form-values";

export async function setGuardrails(team_id: string, _: Outcome, form: FormData): Promise<Outcome> {
  const lines = text(form, "blocked_topics").split("\n");
  const body: Guardrails = {
    pii_mode: text(form, "pii_mode") as Guardrails["pii_mode"],
    blocked_topics: lines.map((line) => line.trim()).filter(Boolean),
    schema_repair: form.has("schema_repair"),
  };
  return change((await controlPlane()).PUT("/api/teams/{team_id}/guardrails", { params: { path: { team_id } }, body }));
}
