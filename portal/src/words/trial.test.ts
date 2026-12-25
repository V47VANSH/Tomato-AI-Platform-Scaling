import { expect, test } from "vitest";

import { sumUpTrial } from "@/words/trial";

test("each request counts once, for the hardest thing that would have happened to it", () => {
  const text = { role: "user", text: "…" };
  const requests = [
    { request_id: "a", texts: [text, text] },
    { request_id: "b", texts: [text] },
    { request_id: "c", texts: [text] },
    { request_id: "d", texts: [text] },
  ];
  const secret = { place: "question", kind: "secrets", action: "hide" as const, count: 1 };
  const word = { place: "answer", kind: "words", action: "refuse" as const, count: 1 };
  const found = [
    { ...secret, text: 0 },
    { ...word, text: 1 },
    { ...secret, text: 2 },
    { ...secret, text: 3, action: "note" as const },
  ];
  expect(sumUpTrial(requests, { found, not_tried: ["web", "web"] })).toEqual({
    requests: 4,
    refused: 1,
    changed: 1,
    noted: 1,
    lines: [
      { what: "key or password in the question, hidden", count: 2, example: "a" },
      { what: "blocked word in the answer, refused", count: 1, example: "a" },
      { what: "key or password in the question, noted", count: 1, example: "c" },
    ],
    notTried: ["web"],
  });
});
