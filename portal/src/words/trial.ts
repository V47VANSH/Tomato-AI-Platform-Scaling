/** What checks would have done with past requests, added up for people. */

import type { PastRequest } from "@/control-plane/schema";
import { describeFinding } from "@/words/checks";

/** The answer of POST /v1/guardrails/try (contracts/gateway.openapi.yaml). */
export type Trial = {
  found: { text: number; place: string; kind: string; action: "refuse" | "hide" | "note"; count: number }[];
  not_tried: string[];
};

export type TrialResult = {
  requests: number;
  refused: number; // requests, and each one only counts for the hardest of these three
  changed: number;
  noted: number;
  lines: { what: string; count: number; example: string }[]; // how many requests, and the id of one of them
  notTried: string[];
};

export function sumUpTrial(requests: PastRequest[], { found, not_tried }: Trial): TrialResult {
  const ownerOf = requests.flatMap(({ request_id, texts }) => texts.map(() => request_id));
  const actions = new Map<string, Set<string>>(); // request -> what would have happened to it
  const lines = new Map<string, Set<string>>(); // what -> requests
  for (const { text, place, kind, action } of found) {
    const request = ownerOf[text];
    if (!request) continue;
    add(actions, request, action);
    add(lines, describeFinding({ kind, place, action: DONE[action] }), request);
  }
  const all = [...actions.values()];
  const refused = all.filter((one) => one.has("refuse")).length;
  const changed = all.filter((one) => !one.has("refuse") && one.has("hide")).length;
  return {
    requests: requests.length,
    refused,
    changed,
    noted: all.length - refused - changed,
    lines: [...lines]
      .map(([what, ids]) => ({ what, count: ids.size, example: [...ids][0]! }))
      .sort((a, b) => b.count - a.count),
    notTried: [...new Set(not_tried)],
  };
}

const DONE = { refuse: "refused", hide: "hidden", note: "noted" };

function add(sets: Map<string, Set<string>>, key: string, value: string) {
  sets.set(key, (sets.get(key) ?? new Set()).add(value));
}
