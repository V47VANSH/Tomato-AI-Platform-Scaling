/** Agents and what they do, in words for people. */

import type { Tone } from "@/components/badge";
import type { Agent, AgentRun, AgentSchedule, AgentStep, AgentThing } from "@/control-plane/schema";

type State = { word: string; tone: Tone };

export function stateOfAgent(agent: Pick<Agent, "is_disabled" | "is_live" | "runs_elsewhere">): State {
  if (agent.is_disabled) return { word: "switched off", tone: "warning" };
  if (agent.runs_elsewhere) return { word: "runs elsewhere", tone: "info" };
  return agent.is_live ? { word: "live", tone: "good" } : { word: "not live yet", tone: "neutral" };
}

export const RUNS: Record<AgentRun["status"], State> = {
  queued: { word: "begins", tone: "neutral" },
  running: { word: "works", tone: "info" },
  waiting: { word: "waits", tone: "warning" },
  done: { word: "answered", tone: "good" },
  failed: { word: "failed", tone: "bad" },
  stopped: { word: "stopped", tone: "neutral" },
};

/** While this is so, the page has to look again. */
export const isGoingOn = (status: AgentRun["status"]) => ["queued", "running", "waiting"].includes(status);

export const BEGAN: Record<AgentRun["began"], string> = {
  chat: "a conversation",
  trial: "a trial",
  api: "a program",
  timetable: "its timetable",
  helper: "another agent",
  customer: "a customer",
};

export const STEPS: Record<AgentStep["kind"], string> = {
  model: "Asked the model",
  tool: "Used the tool",
  helper: "Asked the agent",
  skill: "Read the skill",
  memory: "Noted something",
};

/** The groups in the choice of what an agent can use, in this order. */
export const USABLE: { kind: AgentThing["kind"]; title: string }[] = [
  { kind: "tool", title: "Tools" },
  { kind: "knowledge_base", title: "Knowledge" },
  { kind: "skill", title: "Skills" },
  { kind: "agent", title: "Other agents that it can ask" },
];

export const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

/** "Every day at 08:00", "Monday and Friday at 17:30" */
export function whenOf({ days, at_time }: Pick<AgentSchedule, "days" | "at_time">): string {
  const names = days.map((day) => DAYS[day - 1] ?? "");
  const last = names.at(-1) ?? "";
  const text =
    days.length === 7
      ? "Every day"
      : days.join() === "1,2,3,4,5"
        ? "Monday to Friday"
        : names.length < 2
          ? last
          : `${names.slice(0, -1).join(", ")} and ${last}`;
  return `${text} at ${at_time.slice(0, 5)}`;
}

/** How a program asks an agent. The answer can take a while, so it asks again until it is there. */
export function writeAgentCode(gateway: string, name: string): Record<string, string> {
  const address = `${gateway}/v1/agents`;
  return {
    curl: [
      `curl ${address}/${name}/runs \\`,
      `  -H "Authorization: Bearer $TOMATO_API_KEY" -H "Content-Type: application/json" \\`,
      `  -d '{"message": "What is new?"}'`,
      "",
      "# With the id out of the answer, until the status is done, failed or stopped:",
      `curl ${address}/runs/ID -H "Authorization: Bearer $TOMATO_API_KEY"`,
    ].join("\n"),
    Python: [
      "import os, time",
      "",
      "import httpx",
      "",
      `gateway = httpx.Client(base_url="${address}", headers={"Authorization": f"Bearer {os.environ['TOMATO_API_KEY']}"})`,
      `run = gateway.post("/${name}/runs", json={"message": "What is new?"}).raise_for_status().json()`,
      `while run["status"] in ("queued", "running", "waiting"):`,
      "    time.sleep(1)",
      `    run = gateway.get(f"/runs/{run['id']}").raise_for_status().json()`,
      `print(run["answer"] or run["problem"])`,
    ].join("\n"),
  };
}
