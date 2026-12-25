"use server";

import { redirect } from "next/navigation";

import { change, makeAndOpen, type Outcome, refused } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import type { NewDatasetItem } from "@/control-plane/schema";
import { readQuestions, type Scorer, UnreadableFile } from "@/words/evaluations";
import { readPairs, text } from "@/words/form-values";

type OneDataset = { team_id: string; dataset_id: string };

export async function addDataset(team_id: string, _: Outcome, form: FormData): Promise<Outcome> {
  const body = { name: text(form, "name"), description: text(form, "description") };
  const added = (await controlPlane()).POST("/api/teams/{team_id}/datasets", { params: { path: { team_id } }, body });
  return makeAndOpen(added, ({ id }) => `/teams/${team_id}/evaluations/datasets/${id}`);
}

export async function changeDataset(path: OneDataset, _: Outcome, form: FormData): Promise<Outcome> {
  const body = { name: text(form, "name"), description: text(form, "description") };
  return change((await controlPlane()).PUT("/api/teams/{team_id}/datasets/{dataset_id}", { params: { path }, body }));
}

export async function removeDataset(path: OneDataset): Promise<Outcome> {
  const removed = await change(
    (await controlPlane()).DELETE("/api/teams/{team_id}/datasets/{dataset_id}", { params: { path } }),
  );
  return removed.kind === "done" ? redirect(`/teams/${path.team_id}/evaluations`) : removed;
}

export async function addQuestion(path: OneDataset, _: Outcome, form: FormData): Promise<Outcome> {
  const variables = readPairs(text(form, "variables"), "=");
  if (variables === null) return refused("Write one variable in each line, like customer = Asha.");
  const question = {
    variables: Object.fromEntries(variables),
    message: text(form, "message"),
    expected: text(form, "expected"),
    scorer: text(form, "scorer") as Scorer,
  };
  return addItems(path, [question]);
}

export async function addFile(path: OneDataset, _: Outcome, form: FormData): Promise<Outcome> {
  const file = form.get("file");
  if (!(file instanceof File)) return refused("Choose a file.");
  try {
    return await addItems(path, readQuestions(await file.text()));
  } catch (error) {
    if (error instanceof UnreadableFile) return refused(error.message);
    throw error;
  }
}

async function addItems(path: OneDataset, items: NewDatasetItem[]): Promise<Outcome> {
  const params = { path };
  return change(
    (await controlPlane()).POST("/api/teams/{team_id}/datasets/{dataset_id}/items", { params, body: { items } }),
  );
}

export async function removeQuestion(path: OneDataset & { item_id: string }): Promise<Outcome> {
  return change(
    (await controlPlane()).DELETE("/api/teams/{team_id}/datasets/{dataset_id}/items/{item_id}", { params: { path } }),
  );
}

export async function startEvaluation(path: OneDataset, _: Outcome, form: FormData): Promise<Outcome> {
  const { team_id, dataset_id } = path;
  const [version_ids, models] = [form.getAll("version").map(String), form.getAll("model").map(String)];
  if (version_ids.length === 0) return refused("Choose at least one version.");
  if (models.length === 0) return refused("Choose at least one model.");
  const body = { dataset_id, version_ids, models, judge_model: text(form, "judge") || null };
  const started = (await controlPlane()).POST("/api/teams/{team_id}/evaluations", {
    params: { path: { team_id } },
    body,
  });
  return makeAndOpen(started, ({ id }) => `/teams/${team_id}/evaluations/${id}`);
}

export async function stopEvaluation(path: { team_id: string; run_id: string }): Promise<Outcome> {
  return change((await controlPlane()).POST("/api/teams/{team_id}/evaluations/{run_id}/stop", { params: { path } }));
}
