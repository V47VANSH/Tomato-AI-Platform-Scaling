// One pretend caller for k6: sends a request, waits for the whole answer, and starts again.
// run.py chooses the address, the number of callers and the time.
import http from "k6/http";
import exec from "k6/execution";
import { sleep } from "k6";
import { Counter, Trend } from "k6/metrics";

const address = __ENV.ADDRESS;
const isChat = address.endsWith("/chat/completions");
const isStream = __ENV.STREAM === "true";
const chatRequest = JSON.stringify({
  model: __ENV.MODEL,
  stream: isStream,
  messages: [{ role: "user", content: "Where is my order?" }],
});
const withKey = { headers: { Authorization: `Bearer ${__ENV.KEY}` } };

// All callers connect at the same instant at the beginning, as real ones never do. That is not what we want to know.
const warmUpMs = Number(__ENV.WARM_UP_SECONDS) * 1000;

// Only complete answers count for the time. A refusal is quick, and would make the average look good.
const answerTime = new Trend("answer_time", true);
const answered = new Counter("answered");
const refused = new Counter("refused");
const failed = new Counter("failed");

export const options = {
  summaryTrendStats: ["med", "p(95)", "p(99)"],
};

export default function () {
  const isCounted = Date.now() - exec.scenario.startTime >= warmUpMs;
  const answer = isChat ? http.post(address, chatRequest, withKey) : http.get(address, withKey);
  // A stream that was cut off also has the status 200. Only [DONE] shows that it is complete.
  const isComplete = !isChat || !isStream || (answer.body || "").includes("[DONE]");
  if (answer.status === 200 && isComplete) {
    if (isCounted) {
      answered.add(1);
      answerTime.add(answer.timings.duration);
    }
  } else if (answer.status === 503 && answer.headers["Retry-After"]) {
    refused.add(isCounted ? 1 : 0);
    sleep(Number(answer.headers["Retry-After"])); // as a well-behaved program does
  } else {
    failed.add(1); // also at the beginning
  }
}

// k6 calls this at the end. run.py reads the numbers from the output.
export function handleSummary(data) {
  const count = (name) => (data.metrics[name] ? data.metrics[name].values.count : 0);
  const time = data.metrics.answer_time ? data.metrics.answer_time.values : {};
  const summary = {
    answered: count("answered"),
    refused: count("refused"),
    failed: count("failed"),
    p50_ms: time.med || 0,
    p95_ms: time["p(95)"] || 0,
    p99_ms: time["p(99)"] || 0,
  };
  return { stdout: JSON.stringify(summary) };
}
