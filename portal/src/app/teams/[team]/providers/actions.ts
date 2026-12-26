"use server";

import { change, makeAndOpen, type Outcome, refused } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { optional, readWhole, text } from "@/words/form-values";
import { readPrice } from "@/words/numbers";
import { type DataLevel, type Format, type ModelKind, readHeaders } from "@/words/providers";

const WRONG_PRICE = "Please write a price in rupees for a million tokens, like 27.50. The highest is 1,00,000.";
const WRONG_CALL_PRICE = "Please write the price of one call in rupees, like 0.25.";
const WRONG_LENGTH = "Please write the longest input as a whole number of tokens.";
const WRONG_HEADERS = "Please write each header on a line of its own, like “X-Team: food”.";

/** vendor: one of the known providers. Null: a server that we do not know. */
export async function addAccount(team: string, vendor: string | null, _: Outcome, form: FormData): Promise<Outcome> {
  const account = readAccount(form);
  if (!account) return refused(WRONG_HEADERS);
  const known_models = form.getAll("known_models").map(String);
  const body = { ...account, name: text(form, "name"), vendor, known_models };
  const params = { path: { team_id: team } };
  const api = await controlPlane();
  return makeAndOpen(
    api.POST("/api/teams/{team_id}/provider-accounts", { params, body }),
    ({ id }) => `/teams/${team}/providers/${id}`,
  );
}

type Account = { team_id: string; account_id: string }; // which one it is about

export async function changeAccount(path: Account, _: Outcome, form: FormData): Promise<Outcome> {
  const body = readAccount(form);
  if (!body) return refused(WRONG_HEADERS);
  return change(
    (await controlPlane()).PUT("/api/teams/{team_id}/provider-accounts/{account_id}", { params: { path }, body }),
  );
}

export async function replaceKey(path: Account, _: Outcome, form: FormData): Promise<Outcome> {
  return replaceSecrets(path, { credential: text(form, "credential") }); // empty removes it
}

export async function replaceHeaders(path: Account, _: Outcome, form: FormData): Promise<Outcome> {
  const headers = readHeaders(text(form, "headers"));
  return headers ? replaceSecrets(path, { headers }) : refused(WRONG_HEADERS, "headers");
}

async function replaceSecrets(path: Account, body: { credential?: string; headers?: Record<string, string> }) {
  const address = "/api/teams/{team_id}/provider-accounts/{account_id}/secrets";
  return change((await controlPlane()).PUT(address, { params: { path }, body }));
}

export async function switchAccount(path: Account, enabled: boolean): Promise<Outcome> {
  const address = "/api/teams/{team_id}/provider-accounts/{account_id}/switch";
  return change((await controlPlane()).PUT(address, { params: { path }, body: { enabled } }));
}

export async function askForApproval(path: Account, _: Outcome, form: FormData): Promise<Outcome> {
  const address = "/api/teams/{team_id}/provider-accounts/{account_id}/approval";
  return change((await controlPlane()).POST(address, { params: { path }, body: { note: text(form, "note") } }));
}

export async function takeBackApproval(path: Account): Promise<Outcome> {
  const address = "/api/platform/teams/{team_id}/provider-accounts/{account_id}/approval";
  return change((await controlPlane()).DELETE(address, { params: { path } }));
}

export async function setDataLevel(path: Account, _: Outcome, form: FormData): Promise<Outcome> {
  const address = "/api/platform/teams/{team_id}/provider-accounts/{account_id}/data-level";
  const body = { data_level: text(form, "data_level") as DataLevel };
  return change((await controlPlane()).PUT(address, { params: { path }, body }));
}

export async function addKnownModels(path: Account, _: Outcome, form: FormData): Promise<Outcome> {
  const names = form.getAll("known_models").map(String);
  if (names.length === 0) return refused("Please tick at least one model.");
  const address = "/api/teams/{team_id}/provider-accounts/{account_id}/known-models";
  return change((await controlPlane()).POST(address, { params: { path }, body: { names } }));
}

/** model_id: the one to change. Null: a new one, which gets a name. */
export async function saveModel(path: Account, model_id: string | null, _: Outcome, form: FormData): Promise<Outcome> {
  const kind = text(form, "kind") as ModelKind;
  const isService = kind === "service";
  const prices = isService ? readCallPrice(form) : readPrices(form);
  if (!prices) return refused(isService ? WRONG_CALL_PRICE : WRONG_PRICE);
  const context_window = isService ? 1 : readWhole(text(form, "context_window")); // a call has no tokens
  if (context_window === null) return refused(WRONG_LENGTH);
  const body = {
    ...prices,
    context_window,
    kind,
    upstream_name: isService ? `${text(form, "method")} ${text(form, "path")}` : text(form, "upstream_name"),
    supports_tools: form.has("supports_tools"),
    supports_json_schema: form.has("supports_json_schema"),
    price_source: text(form, "source") || null,
  };
  const api = await controlPlane();
  const address = "/api/teams/{team_id}/provider-accounts/{account_id}/models";
  if (!model_id) return change(api.POST(address, { params: { path }, body: { ...body, name: text(form, "name") } }));
  return change(api.PUT(`${address}/{model_id}`, { params: { path: { ...path, model_id } }, body }));
}

export async function switchModel(path: Account, model_id: string, _: Outcome, form: FormData): Promise<Outcome> {
  const quality = optional(text(form, "quality"), readPart);
  if (quality === "wrong") return refused("The quality is a number from 0 to 1, like 0.82.", "quality");
  const address = "/api/teams/{team_id}/provider-accounts/{account_id}/models/{model_id}/switch";
  const body = { enabled: form.has("enabled"), quality, is_slow: form.has("is_slow") };
  return change((await controlPlane()).PUT(address, { params: { path: { ...path, model_id } }, body }));
}

export async function addPrice(model_id: string, _: Outcome, form: FormData): Promise<Outcome> {
  const isService = form.has("call");
  const prices = isService ? readCallPrice(form) : readPrices(form);
  if (!prices) return refused(isService ? WRONG_CALL_PRICE : WRONG_PRICE);
  const body = { ...prices, source_url: text(form, "source") };
  const params = { path: { model_id } };
  return change((await controlPlane()).POST("/api/platform/models/{model_id}/prices", { params, body }));
}

/** Null if the headers make no sense. An empty key or no header means: as before, so a new account has none. */
function readAccount(form: FormData) {
  const headers = readHeaders(text(form, "headers"));
  if (!headers) return null;
  return {
    format: text(form, "format") as Format,
    base_url: text(form, "base_url"),
    data_level: text(form, "data_level") as DataLevel,
    credential: text(form, "credential") || null,
    headers: Object.keys(headers).length > 0 ? headers : null,
  };
}

function readPrices(form: FormData) {
  const input = readPrice(text(form, "input"));
  const output = readPrice(text(form, "output"));
  const cacheRead = optional(text(form, "cache_read"), readPrice);
  const cacheWrite = optional(text(form, "cache_write"), readPrice);
  if (input === null || output === null || cacheRead === "wrong" || cacheWrite === "wrong") return null;
  return {
    input_micro_inr_per_mtok: input,
    output_micro_inr_per_mtok: output,
    cache_read_micro_inr_per_mtok: cacheRead,
    cache_write_micro_inr_per_mtok: cacheWrite,
    call_micro_inr: 0,
  };
}

/** For one call of a web service, which has no tokens. */
function readCallPrice(form: FormData) {
  const call_micro_inr = readPrice(text(form, "call"));
  return call_micro_inr === null ? null : { input_micro_inr_per_mtok: 0, output_micro_inr_per_mtok: 0, call_micro_inr };
}

/** "0.82". Null if it is no number from 0 to 1. */
function readPart(text: string): number | null {
  const part = /^(0|1|0?\.\d+|1\.0+)$/.test(text) ? Number(text) : null; // "0", "1", "0.82", ".5", "1.0"
  return part !== null && part <= 1 ? part : null;
}
