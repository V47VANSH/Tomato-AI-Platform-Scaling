import { describe, expect, it } from "vitest";

import type { DocumentVersion, KnowledgeDocument } from "@/control-plane/schema";
import { sizeOf, stateOfDocument, stateOfVersion } from "@/words/knowledge";

const version = (changes: Partial<DocumentVersion>) =>
  stateOfVersion({ state: "ready", decision: "approved", is_current: false, ...changes } as DocumentVersion).word;
const document = (changes: Partial<KnowledgeDocument>) =>
  stateOfDocument({ enabled: true, version: 1, waiting: 0, ...changes } as KnowledgeDocument).word;

describe("the state of a document", () => {
  it("says what somebody has to know first", () => {
    expect(version({ is_current: true })).toBe("counts today");
    expect(version({})).toBe("does not count today");
    expect(version({ decision: "waiting" })).toBe("waits for approval");
    expect(version({ decision: "waiting", state: "queued" })).toBe("is being read");
    expect(version({ decision: "waiting", state: "failed" })).toBe("could not be read");
    expect(version({ decision: "refused", state: "failed" })).toBe("refused");
    expect(document({})).toBe("on");
    expect(document({ waiting: 1 })).toBe("new version waits");
    expect(document({ version: null, waiting: 1 })).toBe("waits for approval");
    expect(document({ version: null })).toBe("does not count");
    expect(document({ enabled: false, waiting: 1 })).toBe("switched off");
  });

  it("writes sizes short", () => {
    expect([12, 12_400, 3_460_000].map(sizeOf)).toEqual(["12 B", "12 KB", "3.5 MB"]);
  });
});
