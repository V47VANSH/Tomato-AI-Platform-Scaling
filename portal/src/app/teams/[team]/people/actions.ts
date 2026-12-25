"use server";

import { change, type Outcome } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import type { Permission } from "@/control-plane/schema";
import { text } from "@/words/form-values";

export async function addPerson(team_id: string, _: Outcome, form: FormData): Promise<Outcome> {
  const body = { email: text(form, "email"), role_id: text(form, "role_id") };
  const api = await controlPlane();
  return change(api.POST("/api/teams/{team_id}/members", { params: { path: { team_id } }, body }));
}

export async function giveRole(team_id: string, person_id: string, _: Outcome, form: FormData): Promise<Outcome> {
  const params = { path: { team_id, person_id } };
  const body = { role_id: text(form, "role_id") };
  return change((await controlPlane()).PUT("/api/teams/{team_id}/members/{person_id}", { params, body }));
}

export async function removePerson(team_id: string, person_id: string): Promise<Outcome> {
  const params = { path: { team_id, person_id } };
  return change((await controlPlane()).DELETE("/api/teams/{team_id}/members/{person_id}", { params }));
}

/** Without a role: a new one. */
export async function saveRole(team_id: string, role_id: string | null, _: Outcome, form: FormData): Promise<Outcome> {
  const body = readRole(form);
  const api = await controlPlane();
  if (!role_id) return change(api.POST("/api/teams/{team_id}/roles", { params: { path: { team_id } }, body }));
  return change(api.PUT("/api/teams/{team_id}/roles/{role_id}", { params: { path: { team_id, role_id } }, body }));
}

export async function removeRole(team_id: string, role_id: string): Promise<Outcome> {
  const params = { path: { team_id, role_id } };
  return change((await controlPlane()).DELETE("/api/teams/{team_id}/roles/{role_id}", { params }));
}

export async function saveSharedRole(role_id: string | null, _: Outcome, form: FormData): Promise<Outcome> {
  const body = readRole(form);
  const api = await controlPlane();
  if (!role_id) return change(api.POST("/api/platform/roles", { body }));
  return change(api.PUT("/api/platform/roles/{role_id}", { params: { path: { role_id } }, body }));
}

export async function removeSharedRole(role_id: string): Promise<Outcome> {
  return change((await controlPlane()).DELETE("/api/platform/roles/{role_id}", { params: { path: { role_id } } }));
}

function readRole(form: FormData) {
  return { name: text(form, "name"), permissions: form.getAll("permissions") as Permission[] };
}

export async function createAccount(_: Outcome, form: FormData): Promise<Outcome> {
  const body = { email: text(form, "email"), name: text(form, "name") };
  const api = await controlPlane();
  return change(api.POST("/api/platform/accounts", { body }), (made) => made.temporary_password);
}

export async function giveNewPassword(person_id: string): Promise<Outcome> {
  const params = { path: { person_id } };
  const api = await controlPlane();
  return change(
    api.POST("/api/platform/accounts/{person_id}/new-password", { params }),
    (made) => made.temporary_password,
  );
}

export async function disableAccount(person_id: string): Promise<Outcome> {
  const params = { path: { person_id } };
  return change((await controlPlane()).POST("/api/platform/accounts/{person_id}/disable", { params }));
}

export async function enableAccount(person_id: string): Promise<Outcome> {
  const params = { path: { person_id } };
  return change((await controlPlane()).POST("/api/platform/accounts/{person_id}/enable", { params }));
}
