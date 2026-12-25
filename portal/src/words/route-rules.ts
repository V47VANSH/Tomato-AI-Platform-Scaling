/** What a route says about one of its models: as somebody types it, as the control plane keeps it, and in a few words. */

import type { Condition, Rules } from "@/control-plane/schema";
import { readWhole } from "@/words/form-values";

/** The fields of the form. All of them are texts, and an empty one means "as usual". */
export type RuleTexts = {
  tries: string;
  pause: string;
  firstWord: string;
  goOnAfter: string; // "400, 422"
  isNeverStandIn: boolean;
  settings: string; // "temperature = 0.2", one in each line
  headers: string; // "X-Region: south", one in each line
  onlyFor: string; // "region = south, west", one in each line
};

export const NO_RULES: RuleTexts = {
  tries: "",
  pause: "",
  firstWord: "",
  goOnAfter: "",
  isNeverStandIn: false,
  settings: "",
  headers: "",
  onlyFor: "",
};

type Problem = { problem: string };

export function readRules(texts: RuleTexts): Rules | Problem {
  const numbers = [];
  for (const [name, text] of [
    ["Tries", texts.tries],
    ["Pause", texts.pause],
    ["Wait for the first word", texts.firstWord],
  ] as const) {
    const number = text.trim() === "" ? null : readWhole(text.trim());
    if (number === null && text.trim() !== "") return { problem: `“${name}” is a whole number, or empty.` };
    numbers.push(number);
  }
  const [tries, pause_ms, first_word_ms] = numbers;

  const statuses = partsOf(texts.goOnAfter, ",").map(readWhole);
  const go_on_after = statuses.filter((status) => status !== null);
  if (go_on_after.length < statuses.length)
    return { problem: "Errors are numbers with a comma between them, like 400, 422." };

  const settings = readPairs(texts.settings, "=");
  if (!settings) return { problem: "Write each setting like temperature = 0.2, in a line of its own." };
  const headers = readPairs(texts.headers, ":");
  if (!headers) return { problem: "Write each header like X-Region: south, in a line of its own." };
  const conditions = readPairs(texts.onlyFor, "=");
  if (!conditions) return { problem: "Write each condition like region = south, west, in a line of its own." };

  return {
    tries,
    pause_ms,
    first_word_ms,
    go_on_after,
    is_never_stand_in: texts.isNeverStandIn,
    settings: Object.fromEntries(settings.map(([name, value]) => [name, readValue(value)])),
    headers: Object.fromEntries(headers),
    only_for: conditions.map(readCondition),
  };
}

export function writeRules(rules: Rules): RuleTexts {
  return {
    tries: String(rules.tries ?? ""),
    pause: String(rules.pause_ms ?? ""),
    firstWord: String(rules.first_word_ms ?? ""),
    goOnAfter: rules.go_on_after.join(", "),
    isNeverStandIn: rules.is_never_stand_in,
    settings: linesOf(rules.settings, " = ", writeValue),
    headers: linesOf(rules.headers, ": ", (value) => value),
    onlyFor: rules.only_for.map(writeCondition).join("\n"),
  };
}

/** Only what is not as usual. An empty list: there are no rules. */
export function describeRules(rules: Rules): string[] {
  const words = rules.only_for.map((condition) => `only for ${writeCondition(condition)}`);
  if (rules.is_never_stand_in) words.push("never a stand-in");
  if (rules.tries) words.push(rules.tries === 1 ? "1 try" : `${rules.tries} tries`);
  if (rules.pause_ms) words.push(`${rules.pause_ms} ms between tries`);
  if (rules.first_word_ms) words.push(`first word within ${rules.first_word_ms} ms`);
  if (rules.go_on_after.length > 0) words.push(`goes on after ${rules.go_on_after.join(", ")}`);
  for (const [name, value] of Object.entries(rules.settings)) words.push(`${name} = ${writeValue(value)}`);
  for (const [name, value] of Object.entries(rules.headers)) words.push(`${name}: ${value}`);
  return words;
}

/** "application" and "environment" belong to the key. Every other name is a label of the request. */
function readCondition([name, values]: [string, string]): Condition {
  const about = name === "application" || name === "environment" ? name : "label";
  return { about, label: about === "label" ? name.replace(/^label /, "") : "", values: partsOf(values, ",") };
}

function writeCondition({ about, label, values }: Condition): string {
  const isUnclear = label === "application" || label === "environment"; // a label with the name of something else
  const name = about !== "label" ? about : isUnclear ? `label ${label}` : label;
  return `${name} = ${values.join(", ")}`;
}

/** 0.2, true and [1, 2] are JSON. Anything else is a text, and needs no quotes. */
function readValue(text: string): Rules["settings"][string] {
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

function writeValue(value: unknown): string {
  const isPlain = typeof value === "string" && readValue(value) === value;
  return isPlain ? value : JSON.stringify(value);
}

/** One pair in each line. Null if a line is not one, or a name is there twice. */
function readPairs(text: string, between: string): [string, string][] | null {
  const pairs: [string, string][] = [];
  for (const line of partsOf(text, "\n")) {
    const place = line.indexOf(between);
    const [name, value] = [line.slice(0, place).trim(), line.slice(place + between.length).trim()];
    if (place < 1 || value === "" || pairs.some(([other]) => other === name)) return null;
    pairs.push([name, value]);
  }
  return pairs;
}

function linesOf<Value>(pairs: Record<string, Value>, between: string, write: (value: Value) => string): string {
  return Object.entries(pairs)
    .map(([name, value]) => name + between + write(value))
    .join("\n");
}

function partsOf(text: string, between: string): string[] {
  return text
    .split(between)
    .map((part) => part.trim())
    .filter((part) => part !== "");
}
