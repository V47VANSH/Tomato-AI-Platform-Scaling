/** Provider accounts and what is behind them, in words for people. */

import type { ModelInAccount, ProviderAccount } from "@/control-plane/schema";

export type ModelKind = ModelInAccount["kind"];
export type DataLevel = ProviderAccount["data_level"];
export type Format = ProviderAccount["format"];

/** What a model answers. "name" is for a list, "about" for whoever has to choose. */
export const MODEL_KINDS: Record<ModelKind, { name: string; about: string }> = {
  chat: { name: "chat", about: "Chat: it answers messages" },
  embedding: { name: "embeddings", about: "Embeddings: it makes a text comparable, for a search" },
  rerank: { name: "reranking", about: "Reranking: it sorts texts by how well they fit a question" },
  moderation: { name: "moderation", about: "Moderation: it says whether a text is harmful" },
};

/** The most sensitive data that may be sent somewhere, the least sensitive first. */
export const DATA_LEVELS: Record<DataLevel, { name: string; about: string }> = {
  public: { name: "public", about: "Public: anybody may read it" },
  internal: { name: "internal", about: "Internal: everyday work, without personal data" },
  confidential: { name: "confidential", about: "Confidential: personal data, contracts, prices" },
  restricted: { name: "restricted", about: "Restricted: payments, health, passwords" },
};

export const FORMATS: Record<Format, string> = {
  openai_format: "OpenAI's format",
  anthropic: "Anthropic's format",
};

/** "X-Team: food" on each line. Null if a line is something else. */
export function readHeaders(text: string): Record<string, string> | null {
  const headers: Record<string, string> = {};
  for (const line of text.split("\n").filter((line) => line.trim())) {
    const [, name, value] = /^\s*([A-Za-z0-9-]+)\s*:\s*(.+?)\s*$/.exec(line) ?? []; // "X-Team: food"
    if (!name || !value) return null;
    headers[name] = value;
  }
  return headers;
}
