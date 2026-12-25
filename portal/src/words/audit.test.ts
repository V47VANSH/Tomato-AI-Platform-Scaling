import { expect, test } from "vitest";

import type { Entry } from "@/control-plane/schema";
import { actionName, actorOf, differences, subjectOf } from "@/words/audit";

const ENTRY: Entry = {
  id: 7,
  at: "2026-12-25T10:30:00Z",
  actor_kind: "person",
  actor_id: "01a2aa5f-ba94-720a-b519-3701ab6befa4",
  actor: "Asha",
  on_behalf_of: null,
  action: "key.created",
  entity: "api_keys",
  entity_id: "01a2aa5f-ba94-720a-b519-3701ab6befa5",
  person: null,
  before: null,
  after: null,
  outcome: "done",
  request_id: null,
};

test.each([
  ["key.created", "Key created"],
  ["guardrail.changed", "Guardrail changed"],
  ["member.admin_assigned", "Made admin by the Platform team"],
  ["cache.switched_off", "Cache switched off"], // on no list
])("the action %s", (action, name) => {
  expect(actionName(action)).toBe(name);
});

test.each<[Partial<Entry>, string | null]>([
  [{ person: "Ravi", after: { name: "not this" } }, "Ravi"],
  [{ after: { name: "Night shift" }, before: { name: "Night" } }, "Night shift"],
  [{ before: { name: "Old script" } }, "Old script"],
  [{ entity: "budgets", entity_id: "month" }, "month"],
  [{ after: { name: 5 } }, null],
  [{}, null],
])("what it was about: %j", (entry, name) => {
  expect(subjectOf({ ...ENTRY, ...entry })).toBe(name);
});

test.each<[Partial<Entry>, string]>([
  [{}, "Asha"],
  [{ actor: null }, "Somebody who left"],
  [{ actor: null, action: "budget.cap_set" }, "The Platform team"],
  [{ actor: null, action: "team.disabled" }, "The Platform team"],
  [{ actor: null, actor_kind: "service", actor_id: "control-plane" }, "The platform itself"],
  [{ actor: null, actor_kind: "agent", actor_id: "refunds" }, "The agent refunds"],
])("who it was: %j", (entry, name) => {
  expect(actorOf({ ...ENTRY, ...entry })).toBe(name);
});

test("only what changed is shown, money as money and times as times", () => {
  const before = { limit_micro_inr: 2_000_500_000, limit_tokens: null, pii_mode: "redact" };
  const after = { limit_micro_inr: 3_000_000_000, limit_tokens: 5_000_000, pii_mode: "redact" };
  expect(differences({ before, after })).toEqual([
    { name: "limit", before: "₹2,000.5", after: "₹3,000" },
    { name: "limit tokens", before: "none", after: "5,000,000" },
  ]);
  const time = "2026-12-25T10:30:00Z";
  const made = { expires_at: time, permissions: ["a", "b"], uses: [], is_test: false, chosen: true, more: { x: 1 } };
  expect(differences({ before: null, after: made }).map((one) => [one.name, one.before, one.after])).toEqual([
    ["expires at", null, "25 Dec 2026, 16:00:00"],
    ["permissions", null, "a, b"],
    ["uses", null, "none"],
    ["is test", null, "no"],
    ["chosen", null, "yes"],
    ["more", null, '{"x":1}'],
  ]);
});

test("what was taken away has only a before", () => {
  expect(differences({ before: { role: "Viewer" }, after: null })).toEqual([
    { name: "role", before: "Viewer", after: null },
  ]);
  expect(differences({ before: null, after: null })).toEqual([]);
});
