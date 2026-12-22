// One pretend caller for k6: sends a request, waits for the whole answer, and starts again.
// run.py chooses the address, the number of callers and the time.
import http from "k6/http";
import { check } from "k6";

const address = __ENV.ADDRESS;
const chatRequest = JSON.stringify({
  model: "mock-ok",
  stream: true,
  messages: [{ role: "user", content: "Where is my order?" }],
});

export const options = {
  summaryTrendStats: ["med", "p(95)", "p(99)"],
};

export default function () {
  const isChat = address.endsWith("/chat/completions");
  const answer = isChat ? http.post(address, chatRequest) : http.get(address);
  check(answer, {
    // A stream that was cut off also has the status 200. Only [DONE] shows that it is complete.
    complete: (r) => r.status === 200 && (!isChat || r.body.includes("[DONE]")),
  });
}

// k6 calls this at the end. run.py reads the numbers from the output.
export function handleSummary(data) {
  const time = data.metrics.http_req_duration.values;
  const checks = data.metrics.checks.values;
  const summary = {
    requests: checks.passes + checks.fails,
    failed: checks.fails,
    p50_ms: time.med,
    p95_ms: time["p(95)"],
    p99_ms: time["p(99)"],
  };
  return { stdout: JSON.stringify(summary) };
}
