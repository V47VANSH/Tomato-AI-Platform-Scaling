/** What each number means. It is shown when somebody points at the number, and written nowhere else. */

export const METRICS = {
  requests: { name: "Requests", meaning: "Everything that reached the gateway, also what it refused." },
  errors: {
    name: "Error rate",
    meaning: "Requests that failed because of us or a provider ÷ all requests. A caller's own mistakes do not count.",
  },
  p50: {
    name: "Delay, p50",
    meaning: "Half of all requests were finished within this time, from the first to the last byte.",
  },
  p95: {
    name: "Delay, p95",
    meaning: "95 of 100 requests were finished within this time, from the first to the last byte.",
  },
  p99: {
    name: "Delay, p99",
    meaning: "99 of 100 requests were finished within this time, from the first to the last byte.",
  },
  spend: {
    name: "Spend",
    meaning:
      "What these requests cost at the providers' list prices of that moment. From the ledger, which counts each one once.",
  },
  tokens: { name: "Tokens", meaning: "Pieces of text, read and written. A word is a little more than one." },
  cacheHits: { name: "Cache hits", meaning: "Answers that came from the cache ÷ all requests. They cost nothing." },
  fallbacks: {
    name: "Fallbacks",
    meaning: "Requests for which the first model failed, so that another one was asked.",
  },
};

export type Metric = keyof typeof METRICS;
