/** Things that can be given to somebody, and the ones who can get them, in words for people. */

import type { ChangeRequest, Grant, Thing } from "@/control-plane/schema";
import { day } from "@/words/times";

type Kind = Thing["kind"];
type Receiver = Grant["to_kind"];
export type MoreAccess = Extract<ChangeRequest["proposal"], { kind: "access" }>;

export const THINGS: Record<Kind, { one: string; many: string }> = {
  provider: { one: "Provider account", many: "Provider accounts" },
  model: { one: "Model", many: "Models" },
  route: { one: "Virtual model", many: "Virtual models" },
  guardrail: { one: "Guardrail group", many: "Guardrail groups" },
  tool_server: { one: "MCP server", many: "MCP servers" },
  tool: { one: "Tool", many: "Tools" },
  knowledge_base: { one: "Knowledge base", many: "Knowledge bases" },
  agent: { one: "Agent", many: "Agents" },
  skill: { one: "Skill", many: "Skills" },
  prompt: { one: "Prompt", many: "Prompts" },
};

const REACHES_ME_THROUGH: Record<Receiver, string> = {
  everyone: "everybody has it",
  team: "your team has it",
  role: "your role has it",
  person: "it was given to you",
  application: "it was given to an application",
};

/** Why somebody may use a thing: "Your team has it, and chose you". */
export function whyMine({ is_ours, is_kept, given_to }: Pick<Thing, "is_ours" | "is_kept" | "given_to">): string {
  const reasons = is_ours ? ["it belongs to your team"] : given_to.map((receiver) => REACHES_ME_THROUGH[receiver]);
  if (is_kept) reasons.push("your team chose you for it");
  const text = reasons.join(", and ") || "somebody gave it to you";
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** Whom a line of an access list is about: "Everyone", "The team Payments", "Ravi", "The role Viewer". */
export function receiverOf({ to_kind, to_name, to_team, is_ours }: Omit<Grant, "id">): string {
  if (to_kind === "everyone") return "Everyone";
  if (to_kind === "team") return is_ours ? `The team ${to_team}` : "This whole team";
  const name = to_name ?? "somebody who left";
  return to_kind === "person" ? name : `The ${to_kind} ${name}`;
}

export function until(ends_at: string | null): string {
  return ends_at ? `until ${day(ends_at)}` : "for good";
}

/** "The model groq-large for Ravi, for 30 days" */
export function wishOf({ thing_kind, thing, to_kind, to_name, days }: MoreAccess): string {
  const receiver = to_kind === "application" ? `the application ${to_name}` : to_name;
  const time = days === null ? "for good" : days === 1 ? "for one day" : `for ${days} days`;
  return `The ${THINGS[thing_kind].one.toLowerCase()} ${thing} for ${receiver}, ${time}`;
}
