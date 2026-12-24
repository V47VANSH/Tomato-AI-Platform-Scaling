import type { ReactNode } from "react";

/** Instead of an empty table: what would be here, and what to do. */
export function NothingHere({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="px-5 py-12 text-center">
      <p className="font-medium">{title}</p>
      {children && <div className="text-muted mx-auto mt-1 max-w-md">{children}</div>}
    </div>
  );
}
