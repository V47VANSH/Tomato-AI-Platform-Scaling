// Callers for k6 who come, stay and go again. run.py starts it inside the cluster.
//
// It counts in windows of ten seconds, so that we see how long callers wait while copies are being added.
import http from "k6/http";
import exec from "k6/execution";
import { sleep } from "k6";
import { Counter, Trend } from "k6/metrics";

const WINDOW_SECONDS = 10;
const STAGES = JSON.parse(__ENV.STAGES); // [[seconds, callers], ...]
const KEYS = __ENV.KEYS.split(" ");
const WINDOWS = Math.ceil(STAGES.reduce((sum, [seconds]) => sum + seconds, 0) / WINDOW_SECONDS) + 4;

const answerTime = new Trend("answer_time", true);
const answered = new Counter("answered");
const refused = new Counter("refused"); // "too much work, come back in a second"
const failed = new Counter("failed"); // everything else, also an answer that was cut off

// k6 only tells a window apart from the others if there is a threshold for it. These are always true.
const thresholds = {};
for (let window = 0; window < WINDOWS; window++) {
  thresholds[`answer_time{window:${window}}`] = ["max>=0"];
  for (const name of ["answered", "refused", "failed"]) thresholds[`${name}{window:${window}}`] = ["count>=0"];
}

export const options = {
  scenarios: {
    waves: {
      executor: "ramping-vus",
      startVUs: STAGES[0][1],
      stages: STAGES.map(([seconds, target]) => ({ duration: `${seconds}s`, target })),
      gracefulStop: "60s",
      gracefulRampDown: "60s", // whoever leaves reads their answer to the end
    },
  },
  summaryTrendStats: ["med", "p(95)", "p(99)"],
  thresholds,
};

export default function () {
  const key = KEYS[exec.vu.idInTest % KEYS.length];
  const answer = http.post(
    "http://proxy:8090/v1/chat/completions",
    JSON.stringify({ model: "auto", stream: true, messages: [{ role: "user", content: "Where is my order?" }] }),
    { headers: { Authorization: `Bearer ${key}`, "Content-Type": "application/json" }, timeout: "60s" },
  );
  const window = { window: String(Math.floor((Date.now() - exec.scenario.startTime) / 1000 / WINDOW_SECONDS)) };
  if (answer.status === 200 && (answer.body || "").includes("[DONE]")) {
    answered.add(1, window);
    answerTime.add(answer.timings.duration, window);
  } else if (answer.status === 503 && answer.headers["Retry-After"]) {
    refused.add(1, window);
    sleep(Number(answer.headers["Retry-After"]));
  } else {
    failed.add(1, window);
    console.error(`status ${answer.status}, ${answer.error}, ${(answer.body || "").slice(-200)}`);
  }
}

export function handleSummary(data) {
  const values = (name) => (data.metrics[name] ? data.metrics[name].values : {});
  const windows = [];
  for (let window = 0; window < WINDOWS; window++) {
    const time = values(`answer_time{window:${window}}`);
    windows.push({
      second: window * WINDOW_SECONDS,
      ...Object.fromEntries(["answered", "refused", "failed"].map((name) => [name, values(`${name}{window:${window}}`).count || 0])),
      p50_ms: time.med || 0,
      p95_ms: time["p(95)"] || 0,
    });
  }
  const totals = Object.fromEntries(["answered", "refused", "failed"].map((name) => [name, values(name).count || 0]));
  return { stdout: `SUMMARY ${JSON.stringify({ totals, windows })}\n` };
}
