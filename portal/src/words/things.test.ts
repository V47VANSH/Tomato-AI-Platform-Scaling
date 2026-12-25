import { describe, expect, it } from "vitest";

import { receiverOf, whyMine, wishOf } from "@/words/things";

describe("why somebody may use a thing", () => {
  it("names the way it came, and that the team chose them", () => {
    expect(whyMine({ is_ours: false, is_kept: false, given_to: ["everyone"] })).toBe("Everybody has it");
    expect(whyMine({ is_ours: false, is_kept: true, given_to: ["team"] })).toBe(
      "Your team has it, and your team chose you for it",
    );
    expect(whyMine({ is_ours: true, is_kept: false, given_to: [] })).toBe("It belongs to your team");
  });
});

describe("a line of an access list", () => {
  const line = {
    may: "use" as const,
    to_id: null,
    to_name: null,
    to_team_id: null,
    to_team: "Payments",
    is_ours: true,
    is_from_owner: true,
    is_for_box: false,
    given_by: null,
    given_at: "2026-12-25T10:00:00Z",
    ends_at: null,
    is_over: false,
  };

  it("says whom it is about", () => {
    expect(receiverOf({ ...line, to_kind: "everyone" })).toBe("Everyone");
    expect(receiverOf({ ...line, to_kind: "team" })).toBe("The team Payments");
    expect(receiverOf({ ...line, to_kind: "team", is_ours: false })).toBe("This whole team");
    expect(receiverOf({ ...line, to_kind: "role", to_name: "Viewer" })).toBe("The role Viewer");
    expect(receiverOf({ ...line, to_kind: "person", to_name: null })).toBe("somebody who left");
  });
});

it("a wish for access is one sentence", () => {
  const wish = {
    kind: "access" as const,
    thing_id: "1",
    to_id: "2",
    thing_kind: "model" as const,
    thing: "groq-large",
  };
  expect(wishOf({ ...wish, to_kind: "person", to_name: "Ravi", days: 30 })).toBe(
    "The model groq-large for Ravi, for 30 days",
  );
  expect(wishOf({ ...wish, to_kind: "application", to_name: "refund-agent", days: null })).toBe(
    "The model groq-large for the application refund-agent, for good",
  );
});
