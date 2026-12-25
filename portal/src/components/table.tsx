import type { ReactNode } from "react";

type Column = string | { name: string; isNumber?: boolean; isHidden?: boolean };

/**
 * A table inside a card. On a narrow screen the table moves sideways, not the page.
 * "isHidden": the column needs no title for the eye, only for a screen reader.
 */
export function Table({ label, columns, children }: { label: string; columns: Column[]; children: ReactNode }) {
  return (
    <div className="relative overflow-x-auto" tabIndex={0} role="region" aria-label={`Table: ${label}`}>
      <table className="w-full border-collapse text-left">
        <thead>
          <tr className="border-line text-muted border-b text-xs">
            {columns.map((column) => {
              const { name, isNumber, isHidden } = typeof column === "string" ? { name: column } : column;
              return (
                <th
                  key={name}
                  scope="col"
                  className={`px-3 py-2.5 font-medium whitespace-nowrap first:pl-5 last:pr-5 ${isNumber ? "text-right" : ""}`}
                >
                  {isHidden ? <span className="sr-only">{name}</span> : name}
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody className="divide-line divide-y">{children}</tbody>
      </table>
    </div>
  );
}

export function Row({ children }: { children: ReactNode }) {
  return <tr className="hover:bg-raised/50">{children}</tr>;
}

type CellParts = { children: ReactNode; isNumber?: boolean; isWide?: boolean };

export function Cell({ children, isNumber, isWide }: CellParts) {
  const look = isNumber ? "text-right tabular-nums whitespace-nowrap" : isWide ? "" : "whitespace-nowrap";
  return <td className={`px-3 py-3 align-middle first:pl-5 last:pr-5 ${look}`}>{children}</td>;
}
