"use server";

import { redirect } from "next/navigation";

import { change, makeAndOpen, type Outcome, refused } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import type { PromptMessage } from "@/control-plane/schema";
import { optional, readWhole, text } from "@/words/form-values";
import { findVariables } from "@/words/prompts";

type OnePrompt = { team_id: string; prompt_id: string };

export async function addPrompt(team_id: string, _: Outcome, form: FormData): Promise<Outcome> {
  const body = { name: text(form, "name"), description: text(form, "description") };
  const added = (await controlPlane()).POST("/api/teams/{team_id}/prompts", { params: { path: { team_id } }, body });
  return makeAndOpen(added, ({ id }) => `/teams/${team_id}/prompts/${id}/write`);
}

export async function changePrompt(path: OnePrompt, _: Outcome, form: FormData): Promise<Outcome> {
  const body = { description: text(form, "description") };
  return change((await controlPlane()).PUT("/api/teams/{team_id}/prompts/{prompt_id}", { params: { path }, body }));
}

export async function removePrompt(path: OnePrompt): Promise<Outcome> {
  const removed = await change(
    (await controlPlane()).DELETE("/api/teams/{team_id}/prompts/{prompt_id}", { params: { path } }),
  );
  return removed.kind === "done" ? redirect(`/teams/${path.team_id}/prompts`) : removed;
}

export async function addVersion(path: OnePrompt, _: Outcome, form: FormData): Promise<Outcome> {
  const roles = form.getAll("role") as PromptMessage["role"][];
  const texts = form.getAll("content").map((content) => String(content).trim());
  const messages = roles.map((role, place) => ({ role, content: texts[place] ?? "" }));
  const usual = findVariables(texts)
    .map((name) => [name, text(form, `usual.${name}`)] as const)
    .filter(([, value]) => value !== "");
  const max_tokens = optional(text(form, "max_tokens"), readWhole);
  if (max_tokens === "wrong") return refused("The longest answer is a whole number of tokens.");
  const answer_schema = optional(text(form, "answer_schema"), readObject);
  if (answer_schema === "wrong") return refused("The form of the answer is not a JSON schema.");
  const body = {
    messages,
    usual: Object.fromEntries(usual),
    model: text(form, "model") || null,
    temperature: text(form, "temperature") ? Number(text(form, "temperature")) : null,
    max_tokens,
    answer_schema,
    note: text(form, "note"),
  };
  const added = (await controlPlane()).POST("/api/teams/{team_id}/prompts/{prompt_id}/versions", {
    params: { path },
    body,
  });
  return makeAndOpen(added, ({ id }) => `/teams/${path.team_id}/prompts/${path.prompt_id}?version=${id}`);
}

function readObject(json: string): Record<string, unknown> | null {
  try {
    const value: unknown = JSON.parse(json);
    return typeof value === "object" && !Array.isArray(value) ? (value as Record<string, unknown> | null) : null;
  } catch {
    return null;
  }
}

export async function setLabel(path: OnePrompt, version_id: string, _: Outcome, form: FormData): Promise<Outcome> {
  const params = { path: { ...path, label: text(form, "label") } };
  return change(
    (await controlPlane()).PUT("/api/teams/{team_id}/prompts/{prompt_id}/labels/{label}", {
      params,
      body: { version_id },
    }),
  );
}

export async function removeLabel(path: OnePrompt, label: string): Promise<Outcome> {
  const params = { path: { ...path, label } };
  return change((await controlPlane()).DELETE("/api/teams/{team_id}/prompts/{prompt_id}/labels/{label}", { params }));
}

export async function release(path: OnePrompt, version_id: string, _: Outcome, form: FormData): Promise<Outcome> {
  const body = { version_id, note: text(form, "note") };
  return change(
    (await controlPlane()).POST("/api/teams/{team_id}/prompts/{prompt_id}/releases", { params: { path }, body }),
  );
}

export async function setReleaseRule(team_id: string, needs_approval: boolean): Promise<Outcome> {
  const params = { path: { team_id } };
  return change((await controlPlane()).PUT("/api/teams/{team_id}/release-rule", { params, body: { needs_approval } }));
}
