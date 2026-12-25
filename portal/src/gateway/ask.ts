import "server-only";

import { readRefusal } from "@/control-plane/answers";
import { controlPlaneFor } from "@/control-plane/client";
import type { Session } from "@/session/login-service";
import { settings } from "@/settings";

/** What the gateway takes, as far as the console uses it. */
export type Question = {
  model: string;
  messages: { role: "system" | "user" | "assistant"; content: string }[];
  temperature?: number;
  max_tokens?: number;
  stream?: boolean;
  tools?: object[];
  tomato?: { prompt: { name: string; version?: number; variables: Record<string, string> } }; // a saved prompt
};

/** For a model that does not chat. */
export type Task = { model: string; input?: string; query?: string; documents?: string[] };

/** One call of a tool, in the words of the protocol for tools (MCP). */
export type ToolCall = { jsonrpc: "2.0"; id: number; method: string; params: object };

/** Checks of guardrails, and texts to try them on. */
export type Trial = { checks: object[]; texts: { role: string; text: string }[] };

/**
 * A question to the gateway, in the name of whoever is signed in. They have no key. The control plane gives a pass for
 * this one question if their role allows it, and the pass never reaches the browser.
 *
 * Every refusal comes back in the form of the gateway, whichever of the two has refused.
 */
export async function askGateway(
  session: Session,
  team: string,
  question: Question | Task | Trial | ToolCall,
  signal: AbortSignal,
  headers: Record<string, string> = {},
  address = "/v1/chat/completions",
): Promise<Response> {
  const path = { team_id: team };
  const given = await controlPlaneFor(session).POST("/api/teams/{team_id}/passes", { params: { path } });
  if (!given.data) {
    const { detail, code } = readRefusal(given.error);
    return Response.json({ error: { message: detail, code } }, { status: given.response.status });
  }
  return fetch(`${settings.gateway}${address}`, {
    method: "POST",
    headers: { ...headers, Authorization: `Bearer ${given.data.secret}`, "Content-Type": "application/json" },
    body: JSON.stringify(question),
    cache: "no-store",
    signal,
  });
}
