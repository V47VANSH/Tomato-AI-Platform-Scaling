"use server";

import { change, makeAndOpen, type Outcome, refused } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readWhole, text } from "@/words/form-values";

type OneAgent = { team_id: string; agent_id: string };

export async function addAgent(team_id: string, _: Outcome, form: FormData): Promise<Outcome> {
  const runs_elsewhere = text(form, "where") === "elsewhere";
  const body = { ...readAgent(form), name: text(form, "name"), is_disabled: false, runs_elsewhere };
  const added = (await controlPlane()).POST("/api/teams/{team_id}/agents", { params: { path: { team_id } }, body });
  return makeAndOpen(added, ({ id }) => `/teams/${team_id}/agents/${id}${runs_elsewhere ? "" : "/build"}`);
}

export async function changeAgent(path: OneAgent, is_disabled: boolean, _: Outcome, form: FormData): Promise<Outcome> {
  return saveAgent(path, { ...readAgent(form), is_disabled });
}

function readAgent(form: FormData) {
  return {
    title: text(form, "title"),
    description: text(form, "description"),
    owner_id: text(form, "owner_id") || null,
    role_id: text(form, "role_id"),
  };
}

type WholeAgent = ReturnType<typeof readAgent> & { is_disabled: boolean };

export async function saveAgent(path: OneAgent, body: WholeAgent): Promise<Outcome> {
  return change((await controlPlane()).PUT("/api/teams/{team_id}/agents/{agent_id}", { params: { path }, body }));
}

export async function addVersion(path: OneAgent, _: Outcome, form: FormData): Promise<Outcome> {
  const [most_steps, most_seconds, most_tokens] = ["most_steps", "most_seconds", "most_tokens"].map((name) =>
    readWhole(text(form, name)),
  );
  if (!most_steps || !most_seconds || !most_tokens) return refused("Please write whole numbers into the three limits.");
  const body = {
    instructions: text(form, "instructions"),
    model: text(form, "model"),
    things: form.getAll("things").map(String),
    remembers: form.has("remembers"),
    serves_customers: form.has("serves_customers"),
    most_steps,
    most_seconds,
    most_tokens,
    note: text(form, "note"),
  };
  const added = (await controlPlane()).POST("/api/teams/{team_id}/agents/{agent_id}/versions", {
    params: { path },
    body,
  });
  return makeAndOpen(added, ({ id }) => `/teams/${path.team_id}/agents/${path.agent_id}/talk?version=${id}`);
}

export async function makeLive(path: OneAgent, version_id: string): Promise<Outcome> {
  const address = "/api/teams/{team_id}/agents/{agent_id}/live";
  return change((await controlPlane()).PUT(address, { params: { path }, body: { version_id } }));
}

function readSchedule(form: FormData) {
  return {
    name: text(form, "name"),
    question: text(form, "question"),
    days: form.getAll("days").map(Number),
    at_time: text(form, "at_time"),
    enabled: form.has("enabled"),
  };
}

const NO_DAY = "Please tick at least one day.";

export async function addSchedule(path: OneAgent, _: Outcome, form: FormData): Promise<Outcome> {
  const body = readSchedule(form);
  if (body.days.length === 0) return refused(NO_DAY);
  const address = "/api/teams/{team_id}/agents/{agent_id}/schedules";
  return change((await controlPlane()).POST(address, { params: { path }, body }));
}

type OneSchedule = OneAgent & { schedule_id: string };

export async function changeSchedule(path: OneSchedule, _: Outcome, form: FormData): Promise<Outcome> {
  const body = readSchedule(form);
  if (body.days.length === 0) return refused(NO_DAY);
  const address = "/api/teams/{team_id}/agents/{agent_id}/schedules/{schedule_id}";
  return change((await controlPlane()).PUT(address, { params: { path }, body }));
}

export async function removeSchedule(path: OneSchedule): Promise<Outcome> {
  const address = "/api/teams/{team_id}/agents/{agent_id}/schedules/{schedule_id}";
  return change((await controlPlane()).DELETE(address, { params: { path } }));
}

export async function ask(path: OneAgent, version_id: string | null, _: Outcome, form: FormData): Promise<Outcome> {
  const begun = (await controlPlane()).POST("/api/teams/{team_id}/agents/{agent_id}/sessions", {
    params: { path },
    body: { question: text(form, "question"), version_id },
  });
  return makeAndOpen(begun, ({ id }) => `/teams/${path.team_id}/agents/${path.agent_id}/talk/${id}`);
}

type OneConversation = OneAgent & { session_id: string };

export async function askAgain(path: OneConversation, _: Outcome, form: FormData): Promise<Outcome> {
  const address = "/api/teams/{team_id}/agents/{agent_id}/sessions/{session_id}/questions";
  const body = { question: text(form, "question") };
  return change((await controlPlane()).POST(address, { params: { path }, body }));
}

export async function stopRun(path: OneConversation & { run_id: string }): Promise<Outcome> {
  const address = "/api/teams/{team_id}/agents/{agent_id}/sessions/{session_id}/runs/{run_id}/stop";
  return change((await controlPlane()).POST(address, { params: { path } }));
}

export async function forget(path: OneAgent & { memory_id: string }): Promise<Outcome> {
  const address = "/api/teams/{team_id}/agents/{agent_id}/memories/{memory_id}";
  return change((await controlPlane()).DELETE(address, { params: { path } }));
}
