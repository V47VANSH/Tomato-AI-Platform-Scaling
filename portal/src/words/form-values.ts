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
