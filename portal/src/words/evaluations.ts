/** Words about data sets and comparisons, and reading a file with questions. */

import type { Tone } from "@/components/badge";
import type { Evaluation, NewDatasetItem } from "@/control-plane/schema";
import { share } from "@/words/numbers";

export type Scorer = NonNullable<NewDatasetItem["scorer"]>;

export const SCORERS: Record<Scorer, string> = {
  exact: "The same text",
  json_fields: "The same fields",
  judge: "A model judges",
};

export const STATES: Record<Evaluation["status"], { word: string; tone: Tone }> = {
  queued: { word: "waits", tone: "neutral" },
  running: { word: "at work", tone: "info" },
  done: { word: "done", tone: "good" },
  failed: { word: "ended early", tone: "bad" },
  stopped: { word: "stopped", tone: "neutral" },
};

export function isOpen({ status }: Pick<Evaluation, "status">): boolean {
  return status === "queued" || status === "running";
}

/** An average score, "87%". */
export function accuracy(score: number | null): string {
  return score === null ? "–" : share(score, 1);
}

/** What a score is called for one answer. */
export function verdict(score: number | null): { word: string; tone: Tone } {
  if (score === null) return { word: "no score", tone: "warning" };
  if (score === 1) return { word: "right", tone: "good" };
  return score === 0 ? { word: "wrong", tone: "bad" } : { word: `partly, ${share(score, 1)}`, tone: "warning" };
}

/** Thrown with a text for people. */
export class UnreadableFile extends Error {}

/**
 * Questions out of a file: one JSON object in each line, or a table (CSV) with names in its first line.
 * In a table, every column that is not "message", "expected" or "scorer" is a variable of the prompt.
 */
export function readQuestions(text: string): NewDatasetItem[] {
  const content = text.replace(/^\uFEFF/, "").trim(); // some programs begin a file with this mark, which nobody sees
  if (content === "") throw new UnreadableFile("There is no question in it.");
  return content.startsWith("{") ? readLines(content) : readTable(content);
}

function readLines(content: string): NewDatasetItem[] {
  return content.split("\n").flatMap((line, place) => {
    if (line.trim() === "") return [];
    try {
      const { variables = {}, message = "", expected, scorer } = JSON.parse(line) as Record<string, unknown>;
      return [makeQuestion(variables as Record<string, unknown>, message, expected, scorer, place + 1)];
    } catch (error) {
      if (error instanceof UnreadableFile) throw error;
      throw new UnreadableFile(`Line ${place + 1} is not a JSON object.`);
    }
  });
}

function readTable(content: string): NewDatasetItem[] {
  const [names = [], ...rows] = readCells(content);
  if (!names.includes("expected")) {
    throw new UnreadableFile('The first line needs the names of the columns, and one of them is "expected".');
  }
  return rows.map((cells, place) => {
    if (cells.length !== names.length) {
      throw new UnreadableFile(`Row ${place + 1} has ${cells.length} cells, and the first line has ${names.length}.`);
    }
    const {
      message = "",
      expected,
      scorer,
      ...variables
    } = Object.fromEntries(names.map((name, i) => [name, cells[i]]));
    return makeQuestion(variables, message, expected, scorer, place + 1);
  });
}

function makeQuestion(
  variables: Record<string, unknown>,
  message: unknown,
  expected: unknown,
  scorer: unknown,
  place: number,
): NewDatasetItem {
  if (expected === undefined || expected === "") throw new UnreadableFile(`Question ${place} has no expected answer.`);
  const isObject = typeof expected === "object";
  const how = scorer || (isObject ? "json_fields" : "exact");
  if (!Object.hasOwn(SCORERS, how as string)) {
    throw new UnreadableFile(`Question ${place}: "scorer" is one of ${Object.keys(SCORERS).join(", ")}.`);
  }
  return {
    variables: Object.fromEntries(Object.entries(variables).map(([name, value]) => [name, String(value)])),
    message: String(message),
    expected: isObject ? JSON.stringify(expected) : String(expected),
    scorer: how as Scorer,
  };
}

/** The rows of a CSV file. Inside "quotes" a cell may have commas and new lines, and "" stands for one quote. */
export function readCells(content: string): string[][] {
  const rows: string[][] = [[]];
  // One cell at a time: in quotes or not, and what comes after it (a comma, a new line, or the end).
  const cell = /(?:"((?:[^"]|"")*)"|([^",\r\n]*))(,|\r?\n|$)/y;
  while (cell.lastIndex <= content.length) {
    const found = cell.exec(content);
    if (!found) throw new UnreadableFile(`Row ${rows.length} has a quote in the wrong place.`);
    const [, quoted, plain = "", after] = found;
    rows.at(-1)!.push(quoted === undefined ? plain.trim() : quoted.replaceAll('""', '"'));
    if (after === "") return rows;
    if (after !== ",") rows.push([]);
  }
  return rows;
}
