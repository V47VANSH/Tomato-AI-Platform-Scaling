import type { ReactNode } from "react";
import { useId } from "react";

import { type Metric, METRICS } from "@/words/metrics";

/** The name of a number. Pointing at it, or the Tab key, shows what it means. */
export function MetricName({ metric }: { metric: Metric }) {
  const id = useId();
  const { name, meaning } = METRICS[metric];
  return (
    <span className="group relative inline-block">
      <button
        type="button"
        aria-describedby={id}
        className="decoration-muted/60 cursor-help rounded text-left underline decoration-dotted underline-offset-4"
      >
        {name}
      </button>
      <span
        id={id}
        role="tooltip"
        className="border-line bg-surface text-ink pointer-events-none invisible absolute top-full left-0 z-20 mt-1.5 w-64 rounded-lg border px-3 py-2 text-xs font-normal whitespace-normal shadow-lg group-focus-within:visible group-hover:visible"
      >
        {meaning}
      </span>
    </span>
  );
}

/** One number that matters, with what it means and a little context. */
export function Tile({ metric, value, beside }: { metric: Metric; value: string; beside?: ReactNode }) {
  return (
    <div
      role="group"
      aria-label={METRICS[metric].name}
      className="border-line bg-surface min-w-0 rounded-xl border px-5 py-4"
    >
      <div className="text-muted text-xs font-medium">
        <MetricName metric={metric} />
      </div>
      <p className="mt-1.5 text-2xl font-semibold tracking-tight">{value}</p>
      <p className="text-muted mt-1 min-h-4 text-xs">{beside}</p>
    </div>
  );
}
