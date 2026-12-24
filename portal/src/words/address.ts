/** Reading and writing the part of an address after the "?". */

export type Search = Record<string, string | string[] | undefined>;

/** The value if it is one of these, else the first of them. Anybody can type anything into an address. */
export function oneOf<Value extends string>(text: Search[string], values: readonly [Value, ...Value[]]): Value {
  return values.find((value) => value === text) ?? values[0];
}

export function readText(text: Search[string]): string | undefined {
  const first = Array.isArray(text) ? text[0] : text;
  return first?.trim() || undefined;
}

/** The same address with some values changed. Without a value, the name is left out. */
export function withSearch(path: string, search: Search, changes: Record<string, string | undefined>): string {
  const names = new URLSearchParams();
  for (const [name, value] of Object.entries({ ...search, ...changes })) {
    const text = readText(value);
    if (text) names.set(name, text);
  }
  const query = names.toString();
  return query ? `${path}?${query}` : path;
}
