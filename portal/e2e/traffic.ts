/** Requests through the real gateways, answered by the pretend provider. They cost nothing and need no network. */

import { expect } from "@playwright/test";

import { run } from "./database";
import { must, type Person, type Team } from "./platform";

const GATEWAY = process.env.GATEWAY_URL ?? "http://localhost:8090";

/** Only teams of a test may ask the pretend provider. Then its models are the only ones that this team asks. */
export function useThePretendProvider(team: Team): void {
  run(`
    UPDATE control.teams SET is_eval = true, default_route_id = (
      SELECT id FROM control.routes WHERE team_id IS NULL AND name = 'test'
    ) WHERE id = '${team.id}';
  `);
}

export async function makeKey(owner: Person, team: Team, application = "refund-agent"): Promise<string> {
  const params = { path: { team_id: team.id } };
  const roles = must(await owner.api.GET("/api/teams/{team_id}/roles", { params }));
  const role_id = roles.find((role) => role.name === "Developer")!.id;
  const applications = must(await owner.api.GET("/api/teams/{team_id}/applications", { params }));
  const known = applications.find((one) => one.name === application);
  const wish = { name: application, description: "" };
  const { id } = known ?? must(await owner.api.POST("/api/teams/{team_id}/applications", { params, body: wish }));
  const body = {
    name: `Key of ${application}`,
    application_id: id,
    environment: "staging" as const,
    role_id,
    uses: ["models" as const, "tools" as const],
  };
  return must(await owner.api.POST("/api/teams/{team_id}/keys", { params, body })).secret;
}

/** A key of a person, for their own programs. */
export async function makeOwnKey(person: Person, team: Team): Promise<string> {
  const params = { path: { team_id: team.id } };
  return must(await person.api.POST("/api/teams/{team_id}/own-keys", { params, body: { name: "Laptop", days: 1 } }))
    .secret;
}

type Wish = {
  question?: string;
  model?: string;
  headers?: Record<string, string>;
  isStream?: boolean;
  tomato?: object; // the fields that only our gateway knows, such as a saved prompt
};

/** One question. A new key and a new team are known to the gateways within a second. */
export async function ask(
  key: string,
  { question = "Where is my order?", model = "auto", headers, isStream, tomato }: Wish = {},
) {
  let answer: Response | undefined;
  await expect(async () => {
    answer = await fetch(`${GATEWAY}/v1/chat/completions`, {
      method: "POST",
      headers: { Authorization: `Bearer ${key}`, "Content-Type": "application/json", ...headers },
      body: JSON.stringify({ model, stream: isStream, tomato, messages: [{ role: "user", content: question }] }),
    });
    expect([401, 503]).not.toContain(answer.status);
  }).toPass({ timeout: 10_000 });
  const text = await answer!.text();
  const { status, headers: given } = answer!;
  const [id, servedBy, cache] = ["x-request-id", "x-tomato-model", "x-tomato-cache"].map((name) => given.get(name));
  return { status, text, id: id!, servedBy, cache };
}

/** A new account is known to the gateways within a second. */
export async function callService(key: string, call: string, content: object) {
  let answer: Response | undefined;
  await expect(async () => {
    answer = await fetch(`${GATEWAY}/v1/services/${call}`, {
      method: "POST",
      headers: { Authorization: `Bearer ${key}`, "Content-Type": "application/json" },
      body: JSON.stringify(content),
    });
    expect(answer.status).toBe(200);
  }).toPass({ timeout: 10_000 });
  return answer!.json();
}

/** One call of a tool, by the protocol for tools. Everything that came back, with the status in front if it was refused. */
export async function useTool(
  key: string,
  server: string,
  tool: string,
  values: object,
  session = "",
): Promise<string> {
  let answer: Response | undefined;
  await expect(async () => {
    answer = await fetch(`${GATEWAY}/mcp/${server}`, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${key}`,
        "Content-Type": "application/json",
        Accept: "application/json, text/event-stream",
        "X-Tomato-Session": session,
      },
      body: JSON.stringify({ jsonrpc: "2.0", id: 1, method: "tools/call", params: { name: tool, arguments: values } }),
    });
    expect([401, 503]).not.toContain(answer.status);
  }).toPass({ timeout: 10_000 });
  return `${answer!.ok ? "" : answer!.status}${await answer!.text()}`;
}

/** The ingester writes a trace about a second after the answer. */
export async function waitForTrace(person: Person, team: Team, id: string): Promise<void> {
  const params = { path: { team_id: team.id, request_id: id } };
  await expect(async () => {
    const { response } = await person.api.GET("/api/teams/{team_id}/requests/{request_id}", { params });
    expect(response.status).toBe(200);
  }).toPass({ timeout: 15_000 });
}
