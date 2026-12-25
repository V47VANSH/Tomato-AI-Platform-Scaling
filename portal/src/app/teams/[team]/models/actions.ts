"use server";

import { change, type Outcome, refused } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { optional, readWhole, text } from "@/words/form-values";
import { readPrice } from "@/words/numbers";

const WRONG_PRICE = "Please write a price in rupees for a million tokens, like 27.50. The highest is 1,00,000.";

export async function switchProvider(provider_id: string, enabled: boolean): Promise<Outcome> {
  const params = { path: { provider_id } };
  return change((await controlPlane()).PUT("/api/platform/providers/{provider_id}", { params, body: { enabled } }));
}

export async function changeModel(model_id: string, _: Outcome, form: FormData): Promise<Outcome> {
  const quality = optional(text(form, "quality"), readPart);
  if (quality === "wrong") return refused("The quality is a number from 0 to 1, like 0.82.", "quality");
  const body = { enabled: form.has("enabled"), quality };
  return change(
    (await controlPlane()).PUT("/api/platform/models/{model_id}", { params: { path: { model_id } }, body }),
  );
}

export async function addPrice(model_id: string, _: Outcome, form: FormData): Promise<Outcome> {
  const prices = readPrices(form);
  if (!prices) return refused(WRONG_PRICE);
  const body = { ...prices, source_url: text(form, "source") };
  const params = { path: { model_id } };
  return change((await controlPlane()).POST("/api/platform/models/{model_id}/prices", { params, body }));
}

/** Without a provider: a new one. A custom model and its server are one thing for us. */
export async function saveCustomModel(provider_id: string | null, _: Outcome, form: FormData): Promise<Outcome> {
  const prices = readPrices(form);
  if (!prices) return refused(WRONG_PRICE);
  const context_window = readWhole(text(form, "context_window"));
  if (context_window === null) return refused("Please write the longest conversation as a whole number of tokens.");
  const body = {
    ...prices,
    name: text(form, "name"),
    base_url: text(form, "base_url"),
    upstream_name: text(form, "upstream_name"),
    supports_tools: form.has("supports_tools"),
    supports_json_schema: form.has("supports_json_schema"),
    context_window,
    price_source: text(form, "source") || null,
    credential: text(form, "credential") || null, // for a change, null keeps the key that we have
  };
  const api = await controlPlane();
  if (!provider_id) return change(api.POST("/api/platform/custom-models", { body }));
  return change(api.PUT("/api/platform/custom-models/{provider_id}", { params: { path: { provider_id } }, body }));
}

export async function replaceCredential(provider_id: string, _: Outcome, form: FormData): Promise<Outcome> {
  const body = { credential: text(form, "credential") }; // empty removes it
  const params = { path: { provider_id } };
  return change((await controlPlane()).PUT("/api/platform/custom-models/{provider_id}/credential", { params, body }));
}

export async function askForApproval(provider_id: string, _: Outcome, form: FormData): Promise<Outcome> {
  const body = { provider_id, note: text(form, "note") };
  return change((await controlPlane()).POST("/api/platform/change-requests/endpoints", { body }));
}

function readPrices(form: FormData) {
  const input = readPrice(text(form, "input"));
  const output = readPrice(text(form, "output"));
  if (input === null || output === null) return null;
  return { input_micro_inr_per_mtok: input, output_micro_inr_per_mtok: output };
}

/** "0.82". Null if it is no number from 0 to 1. */
function readPart(text: string): number | null {
  const part = /^(0|1|0?\.\d+|1\.0+)$/.test(text) ? Number(text) : null; // "0", "1", "0.82", ".5", "1.0"
  return part !== null && part <= 1 ? part : null;
}
