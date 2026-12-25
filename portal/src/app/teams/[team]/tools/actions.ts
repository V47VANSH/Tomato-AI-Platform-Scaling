"use server";

import { change, makeAndOpen, type Outcome, refused } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { text } from "@/words/form-values";
import { type DataLevel, readHeaders } from "@/words/providers";
import type { Effect } from "@/words/tools";

const WRONG_HEADERS = "Please write each header on a line of its own, like “X-Team: food”.";
const NO_TOOL = "Please tick at least one tool.";

type Server = { team_id: string; server_id: string }; // which one it is about

export async function addServer(team_id: string, _: Outcome, form: FormData): Promise<Outcome> {
  const server = readServer(form);
  if (!server) return refused(WRONG_HEADERS, "headers");
  const api = await controlPlane();
  const document = text(form, "document") || null; // for a web service, whose tools we know from it
  const body = { ...server, name: text(form, "name"), description: text(form, "description"), document };
  const params = { path: { team_id } };
  return makeAndOpen(api.POST("/api/teams/{team_id}/tool-servers", { params, body }), async ({ id }) => {
    // At once, so that somebody finds its tools there. If it does not answer, the page of the server says why.
    const path = { team_id, server_id: id };
    // Where everybody signs in themselves, they have to do that first.
    const canLook = !document && server.sign_in === "key";
    if (canLook) await api.POST("/api/teams/{team_id}/tool-servers/{server_id}/look", { params: { path } });
    return `/teams/${team_id}/tools/${id}`;
  });
}

export async function changeServer(path: Server, _: Outcome, form: FormData): Promise<Outcome> {
  const body = readServer(form);
  if (!body) return refused(WRONG_HEADERS, "headers");
  return change(
    (await controlPlane()).PUT("/api/teams/{team_id}/tool-servers/{server_id}", { params: { path }, body }),
  );
}

export async function lookAgain(path: Server): Promise<Outcome> {
  return change(
    (await controlPlane()).POST("/api/teams/{team_id}/tool-servers/{server_id}/look", { params: { path } }),
  );
}

export async function replaceDocument(path: Server, _: Outcome, form: FormData): Promise<Outcome> {
  const address = "/api/teams/{team_id}/tool-servers/{server_id}/document";
  const body = { document: text(form, "document") };
  return change((await controlPlane()).PUT(address, { params: { path }, body }));
}

export async function replaceKey(path: Server, _: Outcome, form: FormData): Promise<Outcome> {
  return replaceSecrets(path, { credential: text(form, "credential") }); // empty removes it
}

export async function replaceHeaders(path: Server, _: Outcome, form: FormData): Promise<Outcome> {
  const headers = readHeaders(text(form, "headers"));
  return headers ? replaceSecrets(path, { headers }) : refused(WRONG_HEADERS, "headers");
}

export async function replaceClient(path: Server, _: Outcome, form: FormData): Promise<Outcome> {
  return replaceSecrets(path, { client_id: text(form, "client_id"), client_secret: text(form, "client_secret") });
}

type Secrets = {
  credential?: string;
  headers?: Record<string, string>;
  client_id?: string;
  client_secret?: string;
};

async function replaceSecrets(path: Server, body: Secrets) {
  const address = "/api/teams/{team_id}/tool-servers/{server_id}/secrets";
  return change((await controlPlane()).PUT(address, { params: { path }, body }));
}

/** The browser goes to the other side, and comes back to /tools/signed-in. */
export async function signIn(path: Server): Promise<Outcome> {
  const api = await controlPlane();
  const begun = api.POST("/api/teams/{team_id}/tool-servers/{server_id}/sign-in", { params: { path } });
  return makeAndOpen(begun, ({ address }) => address);
}

export async function signOut(path: Server): Promise<Outcome> {
  return change(
    (await controlPlane()).DELETE("/api/teams/{team_id}/tool-servers/{server_id}/sign-in", { params: { path } }),
  );
}

export async function markTool(path: Server, tool_id: string, _: Outcome, form: FormData): Promise<Outcome> {
  const body = {
    enabled: form.has("enabled"),
    effect: text(form, "effect") as Effect,
    needs_approval: form.has("needs_approval"),
    own_description: text(form, "own_description") || null,
  };
  const address = "/api/teams/{team_id}/tool-servers/{server_id}/tools/{tool_id}";
  return change((await controlPlane()).PUT(address, { params: { path: { ...path, tool_id } }, body }));
}

export async function askForApproval(path: Server, _: Outcome, form: FormData): Promise<Outcome> {
  const address = "/api/teams/{team_id}/tool-servers/{server_id}/approval";
  return change((await controlPlane()).POST(address, { params: { path }, body: { note: text(form, "note") } }));
}

export async function switchServer(path: Server, enabled: boolean): Promise<Outcome> {
  const address = "/api/teams/{team_id}/tool-servers/{server_id}/switch";
  return change((await controlPlane()).PUT(address, { params: { path }, body: { enabled } }));
}

export async function removeServer(path: Server): Promise<Outcome> {
  const removed = (await controlPlane()).DELETE("/api/teams/{team_id}/tool-servers/{server_id}", { params: { path } });
  return makeAndOpen(removed, () => `/teams/${path.team_id}/tools`);
}

export async function takeBackApproval(path: Server): Promise<Outcome> {
  const address = "/api/platform/teams/{team_id}/tool-servers/{server_id}/approval";
  return change((await controlPlane()).DELETE(address, { params: { path } }));
}

export async function setDataLevel(path: Server, _: Outcome, form: FormData): Promise<Outcome> {
  const address = "/api/platform/teams/{team_id}/tool-servers/{server_id}/data-level";
  const body = { data_level: text(form, "data_level") as DataLevel };
  return change((await controlPlane()).PUT(address, { params: { path }, body }));
}

export async function setResultLevel(path: Server, _: Outcome, form: FormData): Promise<Outcome> {
  const address = "/api/teams/{team_id}/tool-servers/{server_id}/result-level";
  const body = { result_level: (text(form, "result_level") || null) as DataLevel | null };
  return change((await controlPlane()).PUT(address, { params: { path }, body }));
}

export async function addVirtualServer(team_id: string, _: Outcome, form: FormData): Promise<Outcome> {
  const tools = readChoice(form);
  if (tools.length === 0) return refused(NO_TOOL);
  const body = { name: text(form, "name"), description: text(form, "description"), tools };
  const api = await controlPlane();
  return makeAndOpen(
    api.POST("/api/teams/{team_id}/virtual-servers", { params: { path: { team_id } }, body }),
    ({ id }) => `/teams/${team_id}/tools/${id}`,
  );
}

export async function changeVirtualServer(path: Server, _: Outcome, form: FormData): Promise<Outcome> {
  const tools = readChoice(form);
  if (tools.length === 0) return refused(NO_TOOL);
  const body = { description: text(form, "description"), tools };
  const address = "/api/teams/{team_id}/virtual-servers/{server_id}";
  return change((await controlPlane()).PUT(address, { params: { path }, body }));
}

/** The ticked tools, each with the name that it gets. */
function readChoice(form: FormData) {
  return form.getAll("tools").map((id) => ({ tool_id: String(id), name: text(form, `name of ${id}`) }));
}

/** Null if the headers make no sense. An empty key or no header means: as before, so a new server has none. */
function readServer(form: FormData) {
  const headers = readHeaders(text(form, "headers"));
  if (!headers) return null;
  return {
    url: text(form, "url"),
    data_level: text(form, "data_level") as DataLevel,
    credential: text(form, "credential") || null,
    headers: Object.keys(headers).length > 0 ? headers : null,
    sign_in: text(form, "sign_in") === "person" ? ("person" as const) : ("key" as const),
    client_id: text(form, "client_id") || null,
    client_secret: text(form, "client_secret"),
  };
}
