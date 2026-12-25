/** Reading what somebody typed into a form. */

export function text(form: FormData, name: string): string {
  const value = form.get(name);
  return typeof value === "string" ? value.trim() : "";
}

/** A field that may stay empty: null then. "wrong", if there is something in it that makes no sense. */
export function optional<Value>(text: string, read: (text: string) => Value | null): Value | null | "wrong" {
  return text === "" ? null : (read(text) ?? "wrong");
}

/** Like "1,000,000" and "1000000". Null if it is not a whole number, or too large to be kept exactly. */
export function readWhole(text: string): number | null {
  if (!/^\d[\d,]*$/.test(text)) return null; // "1,000,000"
  const number = Number(text.replaceAll(",", ""));
  return Number.isSafeInteger(number) ? number : null;
}

/** One pair in each line. Null if a line is not one, or a name is there twice. */
export function readPairs(text: string, between: string): [string, string][] | null {
  const pairs: [string, string][] = [];
  for (const line of partsOf(text, "\n")) {
    const place = line.indexOf(between);
    const [name, value] = [line.slice(0, place).trim(), line.slice(place + between.length).trim()];
    if (place < 1 || value === "" || pairs.some(([other]) => other === name)) return null;
    pairs.push([name, value]);
  }
  return pairs;
}

/** The parts of a list, without empty ones. */
export function partsOf(text: string, between: string): string[] {
  return text
    .split(between)
    .map((part) => part.trim())
    .filter((part) => part !== "");
}
