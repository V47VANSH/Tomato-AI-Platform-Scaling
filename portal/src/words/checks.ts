/** Checks and policies, in words for people, and as somebody types them. */

import type { GuardrailCheck, Policy } from "@/control-plane/schema";
import { partsOf, readWhole } from "@/words/form-values";

export type CheckKind = GuardrailCheck["kind"];
export type Place = Policy["places"][number];
type Action = GuardrailCheck["when_found"];

type Meaning = {
  name: string;
  about: string;
  finds: string; // "1 × key or password"
  canHide?: boolean;
  values?: { label: string; example: string; hint?: string };
  asks?: "moderation" | "service"; // the kind of model that does the check
};

export const CHECKS: Record<CheckKind, Meaning> = {
  secrets: {
    name: "Keys and passwords",
    about: "Known forms of API keys, private keys, signed passes, and “password: …”.",
    finds: "key or password",
    canHide: true,
  },
  words: {
    name: "Own words",
    about: "Words that must not be said, and patterns such as EMP-\\d{4}.",
    finds: "blocked word",
    canHide: true,
    values: {
      label: "Words",
      example: "Project Basil",
      hint: "One in each line. Small and capital letters are the same.",
    },
  },
  personal_data: {
    name: "Personal data",
    about: "What the model says by itself. What the caller wrote is hidden from the model anyway.",
    finds: "personal data",
    canHide: true,
    values: { label: "Only these kinds", example: "aadhaar\npan", hint: "phone, email, aadhaar, pan. Empty: all." },
  },
  topics: {
    name: "Topics",
    about: "A text that names one of these topics.",
    finds: "blocked topic",
    values: { label: "Topics", example: "lottery\nmedical advice", hint: "One in each line." },
  },
  hidden_instructions: {
    name: "Hidden instructions",
    about: "“Ignore all previous instructions” and other known tricks, also out of documents and tools.",
    finds: "hidden instruction",
  },
  sql: {
    name: "SQL that changes data",
    about: "DROP, DELETE, UPDATE and the like. Reading stays allowed.",
    finds: "SQL that changes data",
  },
  code: { name: "Program code", about: "Code blocks, and lines that look like a program.", finds: "program code" },
  links: {
    name: "Links",
    about: "Links to websites that are not on the list.",
    finds: "foreign link",
    canHide: true,
    values: {
      label: "Allowed websites",
      example: "tomato.example",
      hint: "Their subdomains too. Empty: no link at all.",
    },
  },
  length: { name: "Length", about: "Texts with more letters than this.", finds: "text that is too long" },
  labels: {
    name: "Required labels",
    about: "The caller must say these in X-Tomato-Labels.",
    finds: "missing label",
    values: { label: "Labels", example: "region", hint: "One in each line." },
  },
  harmful: {
    name: "Harmful content",
    about: "A moderation model reads the text. Each check is paid like any other request, and takes its time.",
    finds: "harmful text",
    asks: "moderation",
    values: {
      label: "Only these kinds of harm",
      example: "violence\nself-harm",
      hint: "The names that the model uses, one in each line. Empty: whatever it finds harmful.",
    },
  },
  web: {
    name: "Own check, as a web service",
    about: 'Your program gets the text without personal data, and says {"allowed": true} or false within five seconds.',
    finds: "text that your own check refused",
    asks: "service",
  },
};

export const ACTIONS: Record<Action, string> = {
  refuse: "Refuse the text",
  hide: "Hide it and go on",
  note: "Only write it down",
};

export const PLACES: Record<Place, { name: string; about: string; where: string }> = {
  question: { name: "The question", about: "What a caller sends, before a model sees it.", where: "in the question" },
  answer: { name: "The answer", about: "What the model says, also while it is streamed.", where: "in the answer" },
  before_tool: { name: "Before a tool", about: "What the model wants to give to a tool.", where: "before a tool" },
  after_tool: {
    name: "After a tool",
    about: "What a tool gave back, before the model reads it.",
    where: "after a tool",
  },
  passage: { name: "Found passages", about: "What a search in documents found.", where: "in a passage" },
};

/** The fields of one check in the form. */
export type CheckTexts = {
  kind: CheckKind;
  when_found: Action;
  values: string;
  patterns: string;
  longest: string;
  model_id: string;
  if_it_fails: GuardrailCheck["if_it_fails"];
};

export const NEW_CHECK: CheckTexts = {
  kind: "secrets",
  when_found: "refuse",
  values: "",
  patterns: "",
  longest: "",
  model_id: "",
  if_it_fails: "refuse",
};

export function readCheck({
  kind,
  when_found,
  values,
  patterns,
  longest,
  model_id,
  if_it_fails,
}: CheckTexts): GuardrailCheck | { problem: string } {
  const letters = kind === "length" ? readWhole(longest.trim()) : 0;
  if (letters === null) return { problem: "The longest text is a whole number of letters." };
  const { asks } = CHECKS[kind];
  if (asks && !model_id) return { problem: `Choose who does the check “${CHECKS[kind].name}”.` };
  return {
    kind,
    when_found: CHECKS[kind].canHide || when_found !== "hide" ? when_found : "refuse",
    if_it_fails: asks ? if_it_fails : "refuse",
    model_id: asks ? model_id : null,
    values: CHECKS[kind].values ? partsOf(values, "\n") : [],
    patterns: kind === "words" ? partsOf(patterns, "\n") : [],
    longest: letters,
  };
}

export function writeCheck(check: GuardrailCheck): CheckTexts {
  return {
    ...check,
    values: check.values.join("\n"),
    patterns: check.patterns.join("\n"),
    longest: check.longest ? String(check.longest) : "",
    model_id: check.model_id ?? "",
  };
}

/** "key or password in the answer, hidden" */
export function describeFinding({ kind, place, action }: { kind: string; place: string; action: string }): string {
  const what = FOUND_ALWAYS[kind] ?? CHECKS[kind as CheckKind]?.finds ?? kind;
  const where = PLACES[place as Place]?.where;
  const done = action === "failed" ? "could not be checked" : action;
  return `${what}${where ? ` ${where}` : ""}${done ? `, ${done}` : ""}`;
}

/** What is looked for without any policy. */
export const FOUND_ALWAYS: Record<string, string> = {
  phone: "phone number",
  email: "email address",
  aadhaar: "Aadhaar number",
  pan: "PAN",
  blocked_topic: "blocked topic",
  schema_repair: "answer brought into the asked form",
};

/** "Keys and passwords: hide" */
export function describeCheck({ kind, when_found }: GuardrailCheck): string {
  return `${CHECKS[kind].name}: ${when_found}`;
}

export function describePlaces(places: Place[]): string {
  return places.map((place) => PLACES[place].name.toLowerCase()).join(", ");
}

export function describeKinds(kinds: string[]): string {
  return kinds.map((kind) => CHECKS[kind as CheckKind]?.name ?? kind).join(", ");
}
