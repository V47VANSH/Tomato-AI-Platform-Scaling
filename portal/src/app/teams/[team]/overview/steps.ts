import type { Overview } from "@/control-plane/schema";
import { clock, day, shortDay } from "@/words/times";

const A_DAY = 86_400; // seconds

/** The names of the steps of a chart: a short one for below it, and a long one that says from when to when. */
export function nameSteps({ points, step_seconds: step }: Pick<Overview, "points" | "step_seconds">) {
  const isLong = points.length * step > A_DAY;
  return points.map(({ at }) => {
    const end = new Date(Date.parse(at) + step * 1000).toISOString();
    return {
      short: isLong ? shortDay(at) : clock(at),
      long: step >= A_DAY ? day(at) : `${shortDay(at)}, ${clock(at)} to ${clock(end)}`,
    };
  });
}
