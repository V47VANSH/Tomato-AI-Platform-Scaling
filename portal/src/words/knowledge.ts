/** Documents that can be searched, in words for people. */

import type { Tone } from "@/components/badge";
import type { DocumentVersion, KnowledgeBase, KnowledgeDocument } from "@/control-plane/schema";

type State = { word: string; tone: Tone };

export function stateOfBase(base: KnowledgeBase): State {
  if (!base.enabled) return { word: "switched off", tone: "warning" };
  if (base.documents === 0) return { word: "empty", tone: "neutral" };
  return { word: "on", tone: "good" };
}

export function stateOfDocument(document: KnowledgeDocument): State {
  if (!document.enabled) return { word: "switched off", tone: "warning" };
  if (document.version === null)
    return document.waiting > 0
      ? { word: "waits for approval", tone: "info" }
      : { word: "does not count", tone: "bad" };
  return document.waiting > 0 ? { word: "new version waits", tone: "info" } : { word: "on", tone: "good" };
}

export const isBeingRead = (version: DocumentVersion) => version.state === "queued" || version.state === "reading";

export function stateOfVersion(version: DocumentVersion): State {
  if (version.decision === "refused") return { word: "refused", tone: "bad" };
  if (version.state === "failed") return { word: "could not be read", tone: "bad" };
  if (isBeingRead(version)) return { word: "is being read", tone: "neutral" };
  if (version.decision === "waiting") return { word: "waits for approval", tone: "info" };
  return version.is_current
    ? { word: "counts today", tone: "good" }
    : { word: "does not count today", tone: "neutral" };
}

const FINDINGS: Record<string, string> = {
  email: "E-mail addresses",
  phone: "Phone numbers",
  aadhaar: "Aadhaar numbers",
  pan: "PAN numbers",
  orders: "Sentences that give orders to a model",
  invisible: "Letters that nobody can see",
};

export const nameOfFinding = (kind: string) => FINDINGS[kind] ?? kind;

/** "12 KB" */
export function sizeOf(bytes: number): string {
  if (bytes < 1000) return `${bytes} B`;
  return bytes < 1_000_000 ? `${Math.round(bytes / 1000)} KB` : `${(bytes / 1_000_000).toFixed(1)} MB`;
}
