/** What the audit log keeps for programs, in words for people. */

import type { Entry } from "@/control-plane/schema";
import { exactRupees } from "@/words/numbers";
import { moment } from "@/words/times";

/** What entries can be about. The word before the dot of an action, and its name in the filter. */
export const KINDS_OF_A_TEAM = {
  application: "Applications",
  key: "Keys",
  member: "People",
  role: "Roles",
  budget: "Budgets and caps",
  guardrail: "Guardrails",
  route: "Virtual models",
  access: "Access",
  provider: "Provider accounts",
  model: "Models",
  tool: "Tools",
  knowledge: "Knowledge",
  prompt: "Prompts",
  dataset: "Data sets",
  evaluation: "Comparisons",
  agent: "Agents",
  skill: "Skills",
  refund: "Refunds for customers",
  request: "Change requests",
  message: "Messages that were read",
  team: "The team itself",
};
export const KINDS_OF_THE_PLATFORM = {
  user: "Accounts",
  provider: "Provider accounts",
  model: "Models",
  price: "Prices",
  route: "Shared virtual models",
  role: "Roles for all teams",
  request: "Change requests",
};

// Only those that would sound strange if they were taken apart. "key.created" is "key created" by itself.
const ACTIONS: Record<string, string> = {
  "access.changed": "how open something is changed",
  "access.given": "access given",
  "access.taken_back": "access taken back",
  "budget.cap_set": "cap set",
  "budget.channel_added": "channel for alerts added",
  "budget.channel_removed": "channel for alerts removed",
  "budget.channel_tested": "channel for alerts tried",
  "budget.limit_changed": "limit changed",
  "budget.limit_created": "limit created",
  "budget.limit_removed": "limit removed",
  "agent.created": "agent made",
  "agent.version_added": "version of an agent made",
  "agent.released": "version of an agent made live",
  "agent.schedule_added": "time in the timetable of an agent added",
  "agent.schedule_changed": "time in the timetable of an agent changed",
  "agent.schedule_removed": "time in the timetable of an agent removed",
  "prompt.version_added": "version of a prompt added",
  "prompt.label_moved": "label of a prompt set",
  "prompt.label_removed": "label of a prompt removed",
  "prompt.released": "version of a prompt put into production",
  "dataset.created": "data set made",
  "dataset.changed": "data set renamed",
  "dataset.removed": "data set removed",
  "dataset.items_added": "questions of a data set added",
  "dataset.item_removed": "question of a data set removed",
  "evaluation.started": "comparison started",
  "evaluation.stopped": "comparison stopped",
  "knowledge.base_added": "knowledge base added",
  "knowledge.base_changed": "knowledge base changed",
  "knowledge.base_removed": "knowledge base removed",
  "knowledge.document_added": "document added",
  "knowledge.document_changed": "document changed",
  "knowledge.document_removed": "document removed",
  "knowledge.question_added": "question to a knowledge base saved",
  "knowledge.question_removed": "question to a knowledge base removed",
  "knowledge.version_added": "version of a document added",
  "knowledge.version_approved": "version of a document approved",
  "knowledge.version_refused": "version of a document refused",
  "member.added": "added to the team",
  "member.admin_assigned": "made admin by the Platform team",
  "member.removed": "removed from the team",
  "member.role_changed": "role of a person changed",
  "application.networks_changed": "networks of an application changed",
  "key.renewed": "key renewed",
  "key.rules_changed": "rules for new keys changed",
  "application.texts_changed": "texts of an application kept or read differently",
  "message.judged": "opinion about an answer given",
  "message.judgement_removed": "opinion about an answer taken back",
  "message.read": "messages of a request read",
  "message.read_many": "messages of many requests read, to try checks",
  "provider.approval_taken_back": "approval of a provider account taken back",
  "provider.changed": "provider account changed",
  "provider.credential_replaced": "key of a provider account replaced",
  "provider.prepared": "provider account prepared",
  "route.default_chosen": "default virtual model chosen",
  "team.cache_changed": "cache of answers changed",
  "team.cache_emptied": "cache of answers emptied",
  "team.audit_log_downloaded": "audit log downloaded",
  "team.text_days_changed": "days that texts are kept changed",
  "team.release_rule_changed": "who may put prompts into production changed",
  "team.refund_rules_changed": "what may be refunded to customers changed",
  "team.requests_downloaded": "list of requests downloaded",
  "tool.approval_taken_back": "approval of an MCP server taken back",
  "tool.call_approved": "call of a tool approved",
  "tool.call_refused": "call of a tool refused",
  "tool.credential_replaced": "key of an MCP server replaced",
  "tool.rule_changed": "rule for calls of tools changed",
  "tool.rule_created": "rule for calls of tools added",
  "tool.rule_removed": "rule for calls of tools removed",
  "tool.server_added": "MCP server added",
  "tool.server_changed": "MCP server changed",
  "tool.server_looked_at": "other tools found at a server",
  "tool.server_removed": "MCP server removed",
  "user.created": "account created",
  "user.disabled": "account disabled",
  "user.enabled": "account enabled",
  "user.password_changed": "own password chosen",
  "user.password_replaced": "temporary password given",
  "user.signed_out": "signed out",
};

/** "key.created"  ->  "Key created". An action that nobody has put on the list is still readable. */
export function actionName(action: string): string {
  const name = ACTIONS[action] ?? action.replace(/[._]/g, " "); // "cache.switched_off"  ->  "cache switched off"
  return name.charAt(0).toUpperCase() + name.slice(1);
}

const ID = /^[0-9a-f]{8}-[0-9a-f]{4}-/; // "01a2aa5f-ba94-720a-b519-3701ab6befa4"

/** Which person, key, role or budget it was about. Null if only an id is known: nobody can read that. */
export function subjectOf({ person, before, after, entity_id }: Entry): string | null {
  const name = after?.name ?? before?.name ?? after?.thing ?? before?.thing;
  if (person) return person;
  if (typeof name === "string") return name;
  return ID.test(entity_id) ? null : entity_id;
}

// A team cannot see who is in the Platform team. But nobody else can do these to it.
const BY_THE_TEAM = [
  "team.audit_log_downloaded",
  "team.cache_changed",
  "team.cache_emptied",
  "team.release_rule_changed",
  "team.requests_downloaded",
  "team.text_days_changed",
];
const BY_THE_PLATFORM_TEAM = ["budget.cap_set", "member.admin_assigned", "request.approved", "request.refused"];

/** Who did it, also if it was no person or somebody whose name this team cannot see. */
export function actorOf({ actor, actor_kind, actor_id, action }: Entry): string {
  if (actor) return actor;
  if (actor_kind === "person") {
    const isOfPlatform =
      BY_THE_PLATFORM_TEAM.includes(action) || (action.startsWith("team.") && !BY_THE_TEAM.includes(action));
    return isOfPlatform ? "The Platform team" : "Somebody who left";
  }
  return actor_kind === "service" ? "The platform itself" : `The ${actor_kind} ${actor_id}`;
}

export type Difference = { name: string; before: string | null; after: string | null };

/** What the change changed. Null on one side: there was, or is, nothing. */
export function differences({ before, after }: Pick<Entry, "before" | "after">): Difference[] {
  const names = new Set([...Object.keys(before ?? {}), ...Object.keys(after ?? {})]);
  const all = [...names].map((name) => ({
    name: nameOf(name),
    before: before && name in before ? valueOf(name, before[name]) : null,
    after: after && name in after ? valueOf(name, after[name]) : null,
  }));
  return all.filter((one) => one.before !== one.after);
}

/** "limit_micro_inr"  ->  "limit" */
function nameOf(name: string): string {
  return name.replace(/_micro_inr/, "").replaceAll("_", " ");
}

const TIME = /^\d{4}-\d\d-\d\dT\d\d:\d\d/; // "2026-12-25T10:30:00Z"

function valueOf(name: string, value: unknown): string {
  if (value === null || value === undefined || value === "") return "none";
  if (typeof value === "boolean") return value ? "yes" : "no";
  if (typeof value === "number") return name.includes("micro_inr") ? exactRupees(value) : value.toLocaleString("en-US");
  if (Array.isArray(value)) return value.map((one) => valueOf("", one)).join(", ") || "none";
  if (typeof value === "object") return JSON.stringify(value);
  return TIME.test(String(value)) ? moment(String(value)) : String(value);
}
