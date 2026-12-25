/** Tools that models can use, in words for people. */

import type { Tone } from "@/components/badge";
import type { ServiceCall, ToolInServer, ToolServer } from "@/control-plane/schema";

export type Effect = NonNullable<ToolInServer["effect"]>;

export const EFFECTS: Record<Effect, { name: string; about: string; tone: Tone }> = {
  read: { name: "reads", about: "It only reads", tone: "good" },
  write: { name: "changes", about: "It changes or adds something", tone: "warning" },
  destroy: { name: "destroys", about: "It can remove something for good", tone: "bad" },
  unknown: { name: "unknown", about: "Nobody knows yet, so it counts as the worst", tone: "bad" },
};

type State = { word: string; tone: Tone };

export function stateOfServer(server: ToolServer): State {
  if (server.waiting_request) return { word: "waits for approval", tone: "info" };
  if (!server.enabled) return { word: "switched off", tone: "warning" };
  if (server.kind === "virtual") return { word: "on", tone: "good" };
  if (!server.is_approved) return { word: "not approved yet", tone: "neutral" };
  if (server.tools.some((tool) => stateOfTool(tool).word === "not approved yet"))
    return { word: "has tools without approval", tone: "info" };
  return { word: "on", tone: "good" };
}

export function stateOfTool(tool: ToolInServer): State {
  if (tool.is_gone) return { word: "gone from its server", tone: "warning" };
  if (!tool.enabled) return { word: "off", tone: "neutral" };
  return tool.is_approved ? { word: "on", tone: "good" } : { word: "not approved yet", tone: "info" };
}

/** Whether somebody can use it at all, whoever it is. */
export const works = (tool: ToolInServer) => stateOfTool(tool).word === "on";

/** "GET /orders/{order_id}" */
export const writeCall = ({ method, path }: ServiceCall) => `${method} ${path}`;

/** What to type in, to try a tool: every argument that it wants, with an empty value of the right kind. */
export function exampleOf(schema: ToolInServer["input_schema"]): string {
  const properties = (schema?.properties ?? {}) as Record<
    string,
    { type?: unknown; default?: unknown; enum?: unknown[] }
  >;
  const required = Array.isArray(schema?.required) ? schema.required : [];
  const names = Object.keys(properties).filter((name) => required.includes(name));
  const example = Object.fromEntries(names.map((name) => [name, emptyValue(properties[name] ?? {})]));
  return JSON.stringify(example, null, 2);
}

function emptyValue({ type, default: usual, enum: choices }: { type?: unknown; default?: unknown; enum?: unknown[] }) {
  if (usual !== undefined) return usual;
  if (choices?.length) return choices[0];
  if (type === "number" || type === "integer") return 0;
  if (type === "boolean") return false;
  if (type === "array") return [];
  return type === "object" ? {} : "";
}
