/** Conditions of routes, policies and limits, as somebody types them: "region = south, west", one in each line. */

import { partsOf, readPairs } from "@/words/form-values";

type Condition<Subject> = { about: Subject | "label"; label: string; values: string[] };

/** Every name that is not a known subject is a label of the request. */
export function readConditions<Subject extends string>(
  text: string,
  subjects: readonly Subject[],
): { read: Condition<Subject>[] } | { problem: string } {
  const pairs = readPairs(text, "=");
  if (!pairs) return { problem: "Write each condition like region = south, west, in a line of its own." };
  return {
    read: pairs.map(([name, values]) => {
      const about = subjects.find((subject) => subject === name) ?? "label";
      return { about, label: about === "label" ? name.replace(/^label /, "") : "", values: partsOf(values, ",") };
    }),
  };
}

export function writeConditions(conditions: Condition<string>[]): string {
  return describeConditions(conditions).join("\n");
}

const SUBJECTS = ["application", "environment", "person", "model", "route", "provider"];

export function describeConditions(conditions: Condition<string>[]): string[] {
  return conditions.map(({ about, label, values }) => {
    const isUnclear = SUBJECTS.includes(label); // a label with the name of something else
    const name = about !== "label" ? about : isUnclear ? `label ${label}` : label;
    return `${name} = ${values.join(", ")}`;
  });
}
