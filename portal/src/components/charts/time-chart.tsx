"use client";

import { type KeyboardEvent, type PointerEvent, useState } from "react";

import { chooseTicks, drawLine, findLonely, makeScale, middleOf } from "@/components/charts/scale";
import { count, duration, rupees } from "@/words/numbers";

const UNITS = { count, duration, rupees };

type Color = "chart" | "chart-low" | "chart-middle" | "chart-high" | "chart-bad";
export type Series = { name: string; color: Color; values: (number | null)[] };

type Parts = {
  title: string;
  kind: "columns" | "lines";
  unit: keyof typeof UNITS;
  times: { short: string; long: string }[];
  series: Series[];
};

/**
 * Values over time. Pointing at it, or the arrow keys, show the exact numbers of one moment, and the same numbers are
 * in a table below: a chart alone would keep some people out.
 */
export function TimeChart({ title, kind, unit, times, series }: Parts) {
  const [chosen, setChosen] = useState<number | null>(null);
  const write = UNITS[unit];
  const values = series.flatMap((one) => one.values).filter((value) => value !== null);
  const { top, ticks } = makeScale(Math.max(0, ...values), { isWhole: unit === "count" });
  const named = chooseTicks(times.length);
  const last = times.length - 1;

  function pointAt(event: PointerEvent<HTMLElement>) {
    const { left, width } = event.currentTarget.getBoundingClientRect();
    const place = Math.floor(((event.clientX - left) / width) * times.length);
    setChosen(Math.min(last, Math.max(0, place)));
  }

  function move(event: KeyboardEvent) {
    const from = chosen ?? last;
    const places: Record<string, number | null> = {
      ArrowLeft: Math.max(0, from - 1),
      ArrowRight: Math.min(last, from + 1),
      Home: 0,
      End: last,
      Escape: null,
    };
    const place = places[event.key];
    if (place === undefined) return;
    event.preventDefault();
    setChosen(place);
  }

  const spoken = chosen ?? last;
  return (
    <figure className="grid gap-3">
      {series.length > 1 && <Legend series={series} />}
      <div className="grid grid-cols-[auto_1fr] gap-x-2">
        <div className="text-muted relative h-44 w-14 text-right text-xs tabular-nums" aria-hidden="true">
          {ticks.map((tick) => (
            <span key={tick} className="absolute right-0 translate-y-1/2" style={{ bottom: `${(100 * tick) / top}%` }}>
              {write(tick)}
            </span>
          ))}
        </div>
        <div
          role="slider"
          tabIndex={0}
          aria-label={`${title}, moment by moment`}
          aria-valuemin={0}
          aria-valuemax={last}
          aria-valuenow={spoken}
          aria-valuetext={`${times[spoken]?.long}: ${series
            .map((one) => `${one.name} ${write(one.values[spoken])}`)
            .join(", ")}`}
          className="relative h-44"
          onPointerMove={pointAt}
          onPointerLeave={() => setChosen(null)}
          onFocus={() => setChosen((place) => place ?? last)}
          onBlur={() => setChosen(null)}
          onKeyDown={move}
        >
          {ticks.map((tick) => (
            <div
              key={tick}
              className="border-line absolute inset-x-0 border-t"
              style={{ bottom: `${(100 * tick) / top}%` }}
            />
          ))}
          {chosen !== null && (
            <div
              className={`absolute inset-y-0 -translate-x-1/2 ${kind === "lines" ? "bg-muted/60 w-px" : "bg-raised"}`}
              style={{
                left: `${middleOf(chosen, times.length)}%`,
                width: kind === "lines" ? undefined : `${100 / times.length}%`,
              }}
            />
          )}
          {kind === "columns" ? <Columns series={series[0]!} top={top} /> : <Lines series={series} top={top} />}
          {chosen !== null && (
            <Readout
              place={middleOf(chosen, times.length)}
              time={times[chosen]!.long}
              rows={series.map((one) => ({ ...one, value: write(one.values[chosen]) }))}
            />
          )}
        </div>
        <div className="text-muted relative col-start-2 mt-1.5 h-4 text-xs" aria-hidden="true">
          {times.map(
            ({ short }, place) =>
              named.has(place) && (
                <span
                  key={place}
                  className="absolute -translate-x-1/2 whitespace-nowrap"
                  style={{ left: `${middleOf(place, times.length)}%` }}
                >
                  {short}
                </span>
              ),
          )}
        </div>
      </div>
      <NumbersTable title={title} times={times} series={series} write={write} />
    </figure>
  );
}

function Legend({ series }: { series: Series[] }) {
  return (
    <ul className="text-muted flex gap-4 text-xs">
      {series.map(({ name, color }) => (
        <li key={name} className="flex items-center gap-1.5">
          <LineKey color={color} />
          {name}
        </li>
      ))}
    </ul>
  );
}

function LineKey({ color }: { color: Color }) {
  return <span className="h-0.5 w-3 rounded-full" style={{ background: `var(--${color})` }} aria-hidden="true" />;
}

function Columns({ series, top }: { series: Series; top: number }) {
  return (
    <div className="absolute inset-0 flex items-end gap-0.5">
      {series.values.map((value, place) => (
        <div key={place} className="flex h-full min-w-0 flex-1 items-end justify-center">
          <div
            className="w-full max-w-6 rounded-t-sm"
            style={{ height: `${(100 * (value ?? 0)) / top}%`, background: `var(--${series.color})` }}
          />
        </div>
      ))}
    </div>
  );
}

function Lines({ series, top }: { series: Series[]; top: number }) {
  return (
    <>
      <svg viewBox="0 0 100 100" preserveAspectRatio="none" className="absolute inset-0 size-full" aria-hidden="true">
        {series.map(({ name, color, values }) => (
          <path
            key={name}
            d={drawLine(values, top)}
            fill="none"
            stroke={`var(--${color})`}
            strokeWidth={2}
            strokeLinejoin="round"
            strokeLinecap="round"
            vectorEffect="non-scaling-stroke"
          />
        ))}
      </svg>
      {series.flatMap(({ name, color, values }) =>
        findLonely(values).map((place) => (
          <span
            key={name + place}
            className="ring-surface absolute size-2 -translate-x-1/2 translate-y-1/2 rounded-full ring-2"
            style={{
              left: `${middleOf(place, values.length)}%`,
              bottom: `${(100 * values[place]!) / top}%`,
              background: `var(--${color})`,
            }}
          />
        )),
      )}
    </>
  );
}

/** The exact numbers of one moment. On the side of the pointer where there is room. */
function Readout({ place, time, rows }: { place: number; time: string; rows: (Series & { value: string })[] }) {
  const side = place > 50 ? { right: `calc(${100 - place}% + 12px)` } : { left: `calc(${place}% + 12px)` };
  return (
    <div
      className="border-line bg-surface pointer-events-none absolute top-1 z-10 grid gap-1 rounded-lg border px-3 py-2 text-xs whitespace-nowrap shadow-lg"
      style={side}
    >
      <p className="text-muted">{time}</p>
      {rows.map(({ name, color, value }) => (
        <p key={name} className="flex items-center gap-2">
          <LineKey color={color} />
          <strong className="font-semibold tabular-nums">{value}</strong>
          <span className="text-muted">{name}</span>
        </p>
      ))}
    </div>
  );
}

type TableParts = Pick<Parts, "title" | "times" | "series"> & { write: (value: number | null | undefined) => string };

function NumbersTable({ title, times, series, write }: TableParts) {
  return (
    <details className="text-xs">
      <summary className="text-muted hover:text-ink w-fit rounded">Show as a table</summary>
      <div className="mt-2 max-h-56 overflow-y-auto" tabIndex={0} role="region" aria-label={`${title} as a table`}>
        <table className="w-full tabular-nums">
          <thead className="bg-surface text-muted sticky top-0">
            <tr>
              <th scope="col" className="py-1 text-left font-medium">
                Time
              </th>
              {series.map(({ name }) => (
                <th key={name} scope="col" className="py-1 text-right font-medium">
                  {name}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {times.map(({ long }, place) => (
              <tr key={place} className="border-line border-t">
                <th scope="row" className="py-1 text-left font-normal">
                  {long}
                </th>
                {series.map(({ name, values }) => (
                  <td key={name} className="py-1 text-right">
                    {write(values[place])}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}
