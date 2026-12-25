import type { ReactNode } from "react";

type Parts = { title?: string; about?: ReactNode; actions?: ReactNode; children?: ReactNode; isFlush?: boolean };

/** A part of a page. "isFlush": its content, such as a table, reaches the edge. */
export function Card({ title, about, actions, children, isFlush }: Parts) {
  return (
    <section className="border-line bg-surface min-w-0 rounded-xl border" aria-label={title}>
      {(title || actions) && (
        <header
          className={`flex flex-wrap items-start justify-between gap-3 px-5 py-4 ${isFlush ? "border-line border-b" : "pb-0"}`}
        >
          <div className="min-w-0">
            {title && <h2 className="font-semibold">{title}</h2>}
            {about && <p className="text-muted mt-0.5 max-w-3xl text-pretty">{about}</p>}
          </div>
          {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
        </header>
      )}
      {children ? <div className={isFlush ? "" : "p-5"}>{children}</div> : <div className="pb-4" />}
    </section>
  );
}
