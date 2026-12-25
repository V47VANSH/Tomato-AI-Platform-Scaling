/** What is different between two texts, line by line. */

export type Line = { kind: "same" | "gone" | "new"; text: string };

/**
 * The longest list of lines that both texts have in the same order stays. Everything else is gone or new.
 * longest[i][j]: how many lines the rests of both texts share, from line i and line j on.
 */
export function compare(before: string, after: string): Line[] {
  const [old, young] = [before.split("\n"), after.split("\n")];
  const longest = Array.from({ length: old.length + 1 }, () => new Array<number>(young.length + 1).fill(0));
  for (let i = old.length - 1; i >= 0; i--) {
    for (let j = young.length - 1; j >= 0; j--) {
      longest[i]![j] =
        old[i] === young[j] ? longest[i + 1]![j + 1]! + 1 : Math.max(longest[i + 1]![j]!, longest[i]![j + 1]!);
    }
  }
  const lines: Line[] = [];
  let [i, j] = [0, 0];
  while (i < old.length || j < young.length) {
    if (i < old.length && j < young.length && old[i] === young[j]) {
      lines.push({ kind: "same", text: old[i++]! });
      j++;
    } else if (j === young.length || (i < old.length && longest[i + 1]![j]! >= longest[i]![j + 1]!)) {
      lines.push({ kind: "gone", text: old[i++]! });
    } else {
      lines.push({ kind: "new", text: young[j++]! });
    }
  }
  return lines;
}
