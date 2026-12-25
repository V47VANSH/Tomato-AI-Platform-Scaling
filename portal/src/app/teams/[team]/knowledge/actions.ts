"use server";

import { change, makeAndOpen, type Outcome, refused } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { text } from "@/words/form-values";
import type { DataLevel } from "@/words/providers";

const LARGEST_FILE = 5_000_000; // the control plane checks it again
const NO_FILE = "Please choose a file.";
const TOO_LARGE = "A file can have 5 MB at most. Please divide it, or take pictures out.";
const NO_DOCUMENT = "Please tick at least one document.";

type Base = { team_id: string; base_id: string };
type Document = Base & { document_id: string };

export async function addBase(team_id: string, isCombined: boolean, _: Outcome, form: FormData): Promise<Outcome> {
  const body = { ...readBase(form, isCombined, true), name: text(form, "name") };
  if (body.documents?.length === 0) return refused(NO_DOCUMENT);
  const api = await controlPlane();
  return makeAndOpen(
    api.POST("/api/teams/{team_id}/knowledge", { params: { path: { team_id } }, body }),
    ({ id }) => `/teams/${team_id}/knowledge/${id}`,
  );
}

type Now = { isCombined: boolean; enabled: boolean };

export async function changeBase(path: Base, now: Now, _: Outcome, form: FormData): Promise<Outcome> {
  const body = readBase(form, now.isCombined, now.enabled);
  if (body.documents?.length === 0) return refused(NO_DOCUMENT);
  return change((await controlPlane()).PUT("/api/teams/{team_id}/knowledge/{base_id}", { params: { path }, body }));
}

function readBase(form: FormData, isCombined: boolean, enabled: boolean) {
  return {
    description: text(form, "description"),
    data_level: text(form, "data_level") as DataLevel,
    enabled,
    documents: isCombined ? form.getAll("documents").map(String) : null,
  };
}

type WholeBase = { description: string; data_level: DataLevel; enabled: boolean; documents: string[] | null };

export async function saveBase(path: Base, body: WholeBase): Promise<Outcome> {
  return change((await controlPlane()).PUT("/api/teams/{team_id}/knowledge/{base_id}", { params: { path }, body }));
}

export async function removeBase(path: Base): Promise<Outcome> {
  const removed = (await controlPlane()).DELETE("/api/teams/{team_id}/knowledge/{base_id}", { params: { path } });
  return makeAndOpen(removed, () => `/teams/${path.team_id}/knowledge`);
}

export async function addDocument(path: Base, _: Outcome, form: FormData): Promise<Outcome> {
  const version = await readVersion(form);
  if (typeof version === "string") return refused(version, "file");
  const body = { ...version, name: text(form, "name"), responsible_id: text(form, "responsible") || null };
  const added = (await controlPlane()).POST("/api/teams/{team_id}/knowledge/{base_id}/documents", {
    params: { path },
    body,
  });
  return makeAndOpen(added, ({ id }) => `/teams/${path.team_id}/knowledge/${path.base_id}/${id}`);
}

export async function addVersion(path: Document, _: Outcome, form: FormData): Promise<Outcome> {
  const body = await readVersion(form);
  if (typeof body === "string") return refused(body, "file");
  const address = "/api/teams/{team_id}/knowledge/{base_id}/documents/{document_id}/versions";
  return change((await controlPlane()).POST(address, { params: { path }, body }));
}

/** The chosen file, or what is wrong with it. */
async function readVersion(form: FormData) {
  const file = form.get("file");
  if (!(file instanceof File) || file.size === 0) return NO_FILE;
  if (file.size > LARGEST_FILE) return TOO_LARGE;
  return {
    file_name: file.name,
    content: Buffer.from(await file.arrayBuffer()).toString("base64"),
    valid_from: text(form, "valid_from") || null,
    valid_until: text(form, "valid_until") || null,
  };
}

type DocumentForm = { enabled: boolean; responsible_id: string | null };

export async function saveDocument(path: Document, body: DocumentForm): Promise<Outcome> {
  const address = "/api/teams/{team_id}/knowledge/{base_id}/documents/{document_id}";
  return change((await controlPlane()).PUT(address, { params: { path }, body }));
}

export async function setResponsible(path: Document, enabled: boolean, _: Outcome, form: FormData): Promise<Outcome> {
  return saveDocument(path, { enabled, responsible_id: text(form, "responsible") || null });
}

export async function removeDocument(path: Document): Promise<Outcome> {
  const address = "/api/teams/{team_id}/knowledge/{base_id}/documents/{document_id}";
  const removed = (await controlPlane()).DELETE(address, { params: { path } });
  return makeAndOpen(removed, () => `/teams/${path.team_id}/knowledge/${path.base_id}`);
}

export async function decideAboutVersion(
  path: Document & { version_id: string },
  is_approved: boolean,
  _: Outcome,
  form: FormData,
): Promise<Outcome> {
  const address = "/api/teams/{team_id}/knowledge/{base_id}/documents/{document_id}/versions/{version_id}";
  const body = { is_approved, reason: text(form, "reason") };
  return change((await controlPlane()).PUT(address, { params: { path }, body }));
}

export async function saveQuestion(path: Base, _: Outcome, form: FormData): Promise<Outcome> {
  const body = { question: text(form, "question"), document_id: text(form, "document") };
  const address = "/api/teams/{team_id}/knowledge/{base_id}/questions";
  return change((await controlPlane()).POST(address, { params: { path }, body }));
}

export async function removeQuestion(path: Base & { question_id: string }): Promise<Outcome> {
  const address = "/api/teams/{team_id}/knowledge/{base_id}/questions/{question_id}";
  return change((await controlPlane()).DELETE(address, { params: { path } }));
}
