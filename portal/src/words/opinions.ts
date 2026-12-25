import type { Opinion } from "@/control-plane/schema";

export const REASONS: Record<NonNullable<Opinion["reason"]>, string> = {
  wrong: "it was wrong",
  incomplete: "something was missing",
  not_followed: "it did not do what was asked",
  harmful: "it was harmful or rude",
  other: "something else",
};
