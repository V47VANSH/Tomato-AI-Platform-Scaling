/** The words of the gateway about a request, in the words of a person. */

import type { Tone } from "@/components/badge";
import type { Attempt, Trace, TraceLine } from "@/control-plane/schema";

type Verdict = { word: string; tone: Tone };

/** How a request ended. The gateway's own code says why, so it is the word for everything that went wrong. */
export function judge({
  status_code: status,
  error_code: code,
}: Pick<TraceLine, "status_code" | "error_code">): Verdict {
  if (!code) return { word: "answered", tone: "good" };
  // 4xx: the caller asked for something that the rules do not allow. Everything else is our fault or a provider's.
  return { word: code.replaceAll("_", " "), tone: status >= 400 && status < 500 ? "warning" : "bad" };
}

const OUTCOMES: Record<string, Verdict> = {
  success: { word: "answered", tone: "good" },
  http_error: { word: "answered with an error", tone: "bad" },
  rate_limited: { word: "too busy", tone: "warning" },
  timeout: { word: "took too long", tone: "bad" },
  connection_error: { word: "could not be reached", tone: "bad" },
  stream_broken: { word: "broke off in the middle", tone: "bad" },
  skipped_open_breaker: { word: "left out: it kept failing before", tone: "neutral" },
  caller_left: { word: "the caller hung up", tone: "neutral" },
};

export function judgeAttempt({ outcome }: Pick<Attempt, "outcome">): Verdict {
  return OUTCOMES[outcome] ?? { word: outcome.replaceAll("_", " "), tone: "neutral" };
}

export const CACHE: Record<string, string> = {
  exact_hit: "The same question was answered before",
  semantic_hit: "A question with the same meaning was answered before",
  miss: "Nothing fitting was there",
  bypass: "Not used for this request",
};

const GUARDS: Record<string, string> = {
  phone: "phone number",
  email: "email address",
  aadhaar: "Aadhaar number",
  pan: "PAN",
  blocked_topic: "blocked topic",
  schema_repair: "answer brought into the asked form",
};

/** "2 × phone number, 1 × email address" */
export function describeGuards({ guardrail_actions: found }: Pick<Trace, "guardrail_actions">): string {
  if (found.length === 0) return "Nothing found";
  return found.map(({ kind, count }) => `${count} × ${GUARDS[String(kind)] ?? kind}`).join(", ");
}
