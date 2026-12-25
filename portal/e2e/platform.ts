/**
 * The people and teams that a test needs. They are made through the platform's own API, in the way the console does it,
 * so a test starts within a tenth of a second and never depends on what another one left behind.
 */

import { randomUUID } from "node:crypto";

import createClient, { type Client } from "openapi-fetch";

import type { paths } from "../src/control-plane/schema";
import type { Session } from "../src/session/login-service";

const CONTROL_PLANE = process.env.CONTROL_PLANE_URL ?? "http://localhost:8000";
const LOGIN_SERVICE = process.env.LOGIN_SERVICE_URL ?? "http://localhost:8901";

// The first admin of tests/pretend-login.env. Everybody may know this password: it opens a console of invented data.
export const FIRST_ADMIN = { email: "admin@tomato.example", password: "only-for-trying-1" };
export const PASSWORD = "four easy little words";
// By these two, the tests find what they have made, and remove it at the end.
export const TEST_DOMAIN = "e2e.tomato.example";
export const TEST_SLUG = "e2e-";
export const SUPPORT_TEAM = "support-in-tests"; // of tests/pretend-support.env

export type Role = "Viewer" | "Developer" | "Manager" | "Admin";
export type Person = {
  id: string;
  name: string;
  email: string;
  password: string;
  session: Session;
  api: Client<paths>;
};
export type Team = { id: string; name: string };

export const PLATFORM: Team = { id: "00000000-0000-7000-8000-000000000001", name: "Platform" };

/** Sign in without the console. Most tests are not about that. */
export async function signIn(email: string, password: string): Promise<{ session: Session; id: string }> {
  const answer = await fetch(`${LOGIN_SERVICE}/auth/v1/token?grant_type=password`, {
    method: "POST",
    headers: { apikey: "pretend-publishable", "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
  if (!answer.ok) throw new Error(`${email} cannot sign in: ${answer.status} ${await answer.text()}`);
  const given = await answer.json();
  const session = { accessToken: given.access_token, renewWith: given.refresh_token, endsAt: given.expires_at };
  return { session, id: given.user.id };
}

export function apiOf(session: Session): Client<paths> {
  const headers = { Authorization: `Bearer ${session.accessToken}` };
  return createClient<paths>({ baseUrl: CONTROL_PLANE, headers });
}

/** An account whose temporary password is still in use, as a platform admin makes it. */
export async function makeAccount(admin: Client<paths>, name: string): Promise<Person> {
  const email = `${name.toLowerCase()}-${randomUUID().slice(0, 8)}@${TEST_DOMAIN}`;
  const made = must(await admin.POST("/api/platform/accounts", { body: { email, name } }));
  const password = made.temporary_password;
  const { session } = await signIn(email, password);
  return { id: made.person_id, name, email, password, session, api: apiOf(session) };
}

export async function makePerson(admin: Client<paths>, name: string): Promise<Person> {
  const person = await makeAccount(admin, name);
  must(await person.api.POST("/api/me/password", { body: { password: PASSWORD } }));
  const { session } = await signIn(person.email, PASSWORD);
  return { ...person, password: PASSWORD, session, api: apiOf(session) };
}

/** A team with one admin. */
export async function makeTeam(admin: Client<paths>, name: string): Promise<{ team: Team; owner: Person }> {
  const slug = TEST_SLUG + randomUUID().slice(0, 8);
  const { id } = must(await admin.POST("/api/platform/teams", { body: { slug, name } }));
  const owner = await makePerson(admin, "Asha");
  const path = { team_id: id, person_id: owner.id };
  must(await admin.PUT("/api/platform/teams/{team_id}/admins/{person_id}", { params: { path } }));
  return { team: { id, name }, owner };
}

export async function join(owner: Person, team: Team, person: Person, role: Role): Promise<void> {
  const params = { path: { team_id: team.id } };
  const roles = must(await owner.api.GET("/api/teams/{team_id}/roles", { params }));
  const role_id = roles.find((one) => one.name === role)!.id;
  must(await owner.api.POST("/api/teams/{team_id}/members", { params, body: { email: person.email, role_id } }));
}

/** The pretend shop with these tools switched on, approved by the first admin. Its full name. */
export async function makeToolServer(
  admin: Client<paths>,
  owner: Person,
  team: Team,
  tools: string[],
): Promise<string> {
  const params = { path: { team_id: team.id } };
  const body = { name: "shop", description: "Orders", url: "http://mock-provider:8900/mcp" };
  const { id: server_id } = must(
    await owner.api.POST("/api/teams/{team_id}/tool-servers", {
      params,
      body: { ...body, data_level: "internal", sign_in: "key" },
    }),
  );
  const path = { team_id: team.id, server_id };
  must(await owner.api.POST("/api/teams/{team_id}/tool-servers/{server_id}/look", { params: { path } }));
  const servers = must(await owner.api.GET("/api/teams/{team_id}/tool-servers", { params }));
  const server = servers.find((one) => one.id === server_id)!;
  for (const tool of server.tools.filter((one) => tools.includes(one.name))) {
    must(
      await owner.api.PUT("/api/teams/{team_id}/tool-servers/{server_id}/tools/{tool_id}", {
        params: { path: { ...path, tool_id: tool.id } },
        body: { enabled: true, effect: tool.effect!, needs_approval: false, own_description: null },
      }),
    );
  }
  const asked = await owner.api.POST("/api/teams/{team_id}/tool-servers/{server_id}/approval", {
    params: { path },
    body: { note: "For a test." },
  });
  const decision = { params: { path: { request_id: must(asked).id } }, body: { is_approved: true, reason: null } };
  must(await admin.PUT("/api/platform/change-requests/tools/{request_id}", decision));
  return server.name;
}

/** The answer, or an error that says what the platform said. */
export function must<Data>({ data, error, response }: { data?: Data; error?: unknown; response: Response }): Data {
  if (!response.ok) throw new Error(`${response.status} ${response.url}: ${JSON.stringify(error)}`);
  return data as Data;
}
