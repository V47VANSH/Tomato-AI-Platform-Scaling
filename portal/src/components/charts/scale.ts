/** The numbers beside a chart: round ones, from zero to a little more than the highest value. */

export type Scale = { top: number; ticks: number[] };

const ROUND = [1, 2, 2.5, 5, 10];
const ROUND_AND_WHOLE = [1, 2, 5, 10];

/** "isWhole": for things that are counted. Nobody can send a quarter of a request. */
export function makeScale(highest: number, { lines = 4, isWhole = false } = {}): Scale {
  if (!(highest > 0)) return { top: 1, ticks: [0] };
  const rough = isWhole ? Math.max(1, highest / lines) : highest / lines;
  const power = 10 ** Math.floor(Math.log10(rough)); // 340  ->  100
  const step = power * (isWhole ? ROUND_AND_WHOLE : ROUND).find((round) => round * power >= rough * 0.999_999)!;
  const steps = Math.ceil((highest / step) * 0.999_999);
  return { top: steps * step, ticks: Array.from({ length: steps + 1 }, (_, number) => number * step) };
}

/** Which of the times get a name under the chart: about so many, at equal distances, and always the last one. */
export function chooseTicks(points: number, wanted = 6): Set<number> {
  const every = Math.max(1, Math.ceil(points / wanted));
  const chosen = new Set<number>();
  for (let place = points - 1; place >= 0; place -= every) chosen.add(place);
  return chosen;
}

/** The parts of a line, broken where there is no value. Places are in hundredths of the width and the height. */
export function drawLine(values: (number | null)[], top: number): string {
  let path = "";
  let isDrawing = false;
  values.forEach((value, place) => {
    if (value === null) {
      isDrawing = false;
      return;
    }
    path += `${isDrawing ? "L" : "M"}${middleOf(place, values.length)} ${round(100 - (100 * value) / top)}`;
    isDrawing = true;
  });
  return path;
}

/** Values without a neighbour. A line through one point is invisible, so these get a dot. */
export function findLonely(values: (number | null)[]): number[] {
  const isThere = (place: number) => values[place] !== null && values[place] !== undefined;
  return values.flatMap((_, place) => (isThere(place) && !isThere(place - 1) && !isThere(place + 1) ? [place] : []));
}

export function middleOf(place: number, points: number): number {
  return round((100 * (place + 0.5)) / points);
}

function round(number: number): number {
  return Math.round(number * 1000) / 1000;
}
