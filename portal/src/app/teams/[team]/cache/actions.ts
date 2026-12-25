"use server";

import { change, type Outcome } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { text } from "@/words/form-values";

export async function saveCache(team_id: string, _: Outcome, form: FormData): Promise<Outcome> {
  const body = {
    enabled: form.has("enabled"),
    similarity_threshold: Number(text(form, "similarity_threshold")),
    ttl_seconds: Number(text(form, "ttl_seconds")),
  };
  return change((await controlPlane()).PUT("/api/teams/{team_id}/cache", { params: { path: { team_id } }, body }));
}

export async function emptyCache(team_id: string): Promise<Outcome> {
  return change((await controlPlane()).DELETE("/api/teams/{team_id}/cache/entries", { params: { path: { team_id } } }));
}
