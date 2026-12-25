"use server";

import { change, type Outcome } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import type { TextsForm } from "@/control-plane/schema";
import { text } from "@/words/form-values";

export async function setTextDays(team_id: string, _: Outcome, form: FormData): Promise<Outcome> {
  const body = { text_days: Number(text(form, "text_days")) };
  return change((await controlPlane()).PUT("/api/teams/{team_id}/kept", { params: { path: { team_id } }, body }));
}

export async function setTextsOfApplication(
  team_id: string,
  application_id: string,
  _: Outcome,
  form: FormData,
): Promise<Outcome> {
  const params = { path: { team_id, application_id } };
  const body: TextsForm = {
    keeps_texts: form.has("keeps_texts"),
    text_readers: text(form, "text_readers") as TextsForm["text_readers"],
  };
  return change(
    (await controlPlane()).PUT("/api/teams/{team_id}/kept/applications/{application_id}", { params, body }),
  );
}
