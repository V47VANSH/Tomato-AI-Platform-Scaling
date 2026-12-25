"use server";

import { change, type Outcome, refused } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import type { RouteForm } from "@/control-plane/schema";
import { readWhole, text } from "@/words/form-values";

/** Without a route: a new one. */
export async function saveRoute(team_id: string, route_id: string | null, _: Outcome, form: FormData) {
  const body = readRoute(form);
  if (!body) return refused(WRONG_WEIGHT);
  const api = await controlPlane();
  if (!route_id) return change(api.POST("/api/teams/{team_id}/routes", { params: { path: { team_id } }, body }));
  return change(api.PUT("/api/teams/{team_id}/routes/{route_id}", { params: { path: { team_id, route_id } }, body }));
}

export async function removeRoute(team_id: string, route_id: string): Promise<Outcome> {
  const params = { path: { team_id, route_id } };
  return change((await controlPlane()).DELETE("/api/teams/{team_id}/routes/{route_id}", { params }));
}

export async function chooseDefault(team_id: string, route_id: string): Promise<Outcome> {
  const params = { path: { team_id } };
  return change((await controlPlane()).PUT("/api/teams/{team_id}/default-route", { params, body: { route_id } }));
}

export async function saveSharedRoute(route_id: string | null, _: Outcome, form: FormData): Promise<Outcome> {
  const body = readRoute(form);
  if (!body) return refused(WRONG_WEIGHT);
  const api = await controlPlane();
  if (!route_id) return change(api.POST("/api/platform/routes", { body }));
  return change(api.PUT("/api/platform/routes/{route_id}", { params: { path: { route_id } }, body }));
}

export async function removeSharedRoute(route_id: string): Promise<Outcome> {
  return change((await controlPlane()).DELETE("/api/platform/routes/{route_id}", { params: { path: { route_id } } }));
}

const WRONG_WEIGHT = "A weight is a whole number from 0 to 100.";

/** Every model has two fields with the same names as those of the others. The order in the form is that of the route. */
function readRoute(form: FormData): RouteForm | null {
  const weights = form.getAll("weight").map((weight) => readWhole(String(weight)));
  const targets = [];
  for (const [place, model] of form.getAll("model").entries()) {
    const weight = weights.length > 0 ? weights[place] : 1; // only a route by weight has fields for them
    if (weight === null || weight === undefined || weight > 100) return null;
    targets.push({ model_id: String(model), weight });
  }
  return { name: text(form, "name"), strategy: text(form, "strategy") as RouteForm["strategy"], targets };
}
