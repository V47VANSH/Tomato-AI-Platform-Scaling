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
export type CheckTexts = { kind: CheckKind; when_found: Action; values: string; patterns: string; longest: string };

export const NEW_CHECK: CheckTexts = { kind: "secrets", when_found: "refuse", values: "", patterns: "", longest: "" };

export function readCheck({
  kind,
  when_found,
  values,
  patterns,
  longest,
}: CheckTexts): GuardrailCheck | { problem: string } {
  const letters = kind === "length" ? readWhole(longest.trim()) : 0;
  if (letters === null) return { problem: "The longest text is a whole number of letters." };
  return {
    kind,
    when_found: CHECKS[kind].canHide || when_found !== "hide" ? when_found : "refuse",
    if_it_fails: "refuse",
    values: CHECKS[kind].values ? partsOf(values, "\n") : [],
    patterns: kind === "words" ? partsOf(patterns, "\n") : [],
    longest: letters,
  };
}

export function writeCheck({ kind, when_found, values, patterns, longest }: GuardrailCheck): CheckTexts {
  const letters = longest ? String(longest) : "";
  return { kind, when_found, values: values.join("\n"), patterns: patterns.join("\n"), longest: letters };
}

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
