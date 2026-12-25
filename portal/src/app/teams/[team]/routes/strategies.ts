import type { Route } from "@/control-plane/schema";

export type Strategy = Route["strategy"];

/** How a route chooses which model is asked first. The others are its fallback. */
export const STRATEGIES: Record<Strategy, { name: string; meaning: string }> = {
  cheapest: {
    name: "Cheapest first",
    meaning: "The model that should cost least for this request, with its answer. The others follow if it fails.",
  },
  fastest: {
    name: "Fastest first",
    meaning: "The model that lately gave its first word soonest. The others follow if it fails.",
  },
  best_quality: {
    name: "Best first",
    meaning: "The model with the best quality in our comparisons. Models that nobody has measured come last.",
  },
  in_order: {
    name: "In this order",
    meaning: "Always the upper model. The others follow if it fails.",
  },
  weighted: {
    name: "Shared by weight",
    meaning:
      "With the weights 3 and 1, three of four conversations go to the first model. A conversation stays with it.",
  },
};
