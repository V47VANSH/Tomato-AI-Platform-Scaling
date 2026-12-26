"use server";

import { change, type Outcome, refused } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import type { RouteForm, Rules } from "@/control-plane/schema";
import { readWhole, text } from "@/words/form-values";
import { readRules, type RuleTexts } from "@/words/route-rules";

/** Without a route: a new one. */
export async function saveRoute(team_id: string, route_id: string | null, _: Outcome, form: FormData) {
  const body = readRoute(form);
  if (typeof body === "string") return refused(body);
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
  if (typeof body === "string") return refused(body);
  const api = await controlPlane();
  if (!route_id) return change(api.POST("/api/platform/routes", { body }));
  return change(api.PUT("/api/platform/routes/{route_id}", { params: { path: { route_id } }, body }));
}

export async function removeSharedRoute(route_id: string): Promise<Outcome> {
  return change((await controlPlane()).DELETE("/api/platform/routes/{route_id}", { params: { path: { route_id } } }));
}

const WRONG_WEIGHT = "A weight is a whole number from 0 to 100.";

/**
 * Every model has fields with the same names as those of the others. The order in the form is that of the route.
 * Returns a text if something in it makes no sense: what is wrong.
 */
function readRoute(form: FormData): RouteForm | string {
  const weights = form.getAll("weight").map((weight) => readWhole(String(weight)));
  const rules = form.getAll("rules").map((texts) => readRules(JSON.parse(String(texts)) as RuleTexts));
  const targets = [];
  for (const [place, model] of form.getAll("model").entries()) {
    const weight = weights.length > 0 ? weights[place] : 1; // only a route by weight has fields for them
    if (weight === null || weight === undefined || weight > 100) return WRONG_WEIGHT;
    const its = rules[place]!;
    if ("problem" in its) return its.problem;
    targets.push({ model_id: String(model), weight, rules: its satisfies Rules });
  }
  const minutes = readWhole(text(form, "keeps_minutes") || "0");
  const slow_after_ms = readWhole(text(form, "slow_after_ms") || "0");
  const percent = readWhole(text(form, "shadow_percent") || "0");
  const shadow_model = text(form, "shadow_model");
  if (shadow_model && !(percent && percent <= 100)) return "Copies are for 1 to 100 of 100 requests.";
  if (minutes === null || slow_after_ms === null) return "Minutes and milliseconds are whole numbers, or empty.";
  return {
    name: text(form, "name"),
    strategy: text(form, "strategy") as RouteForm["strategy"],
    keeps_model_s: minutes * 60,
    slow_after_ms,
    is_personal: form.has("is_personal"),
    shadow: shadow_model ? { model_id: shadow_model, percent: percent! } : null,
    targets,
  };
}
