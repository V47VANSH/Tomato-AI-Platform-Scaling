import { type ComponentProps, type ReactNode, useId } from "react";

const BOX =
  "w-full rounded-lg border border-line bg-surface px-3 text-sm placeholder:text-muted/70 disabled:opacity-60 aria-invalid:border-bad";

type Around = { label: string; hint?: ReactNode };

export function Field({ label, hint, className = "", ...rest }: ComponentProps<"input"> & Around) {
  return (
    <Labelled label={label} hint={hint}>
      {(ids) => <input className={`${BOX} h-9 ${className}`} {...ids} {...rest} />}
    </Labelled>
  );
}

export function TextArea({ label, hint, className = "", ...rest }: ComponentProps<"textarea"> & Around) {
  return (
    <Labelled label={label} hint={hint}>
      {(ids) => <textarea className={`${BOX} py-2 ${className}`} {...ids} {...rest} />}
    </Labelled>
  );
}

export function Choice({ label, hint, children, ...rest }: ComponentProps<"select"> & Around) {
  return (
    <Labelled label={label} hint={hint}>
      {(ids) => (
        <select className={`${BOX} h-9 pr-8`} {...ids} {...rest}>
          {children}
        </select>
      )}
    </Labelled>
  );
}

export function CheckBox({ label, hint, ...rest }: ComponentProps<"input"> & Around) {
  return (
    <label className="flex items-start gap-2.5">
      <input type="checkbox" className="accent-accent-fill mt-0.5 size-4 shrink-0" {...rest} />
      <span>
        {label}
        {hint && <span className="text-muted block text-xs">{hint}</span>}
      </span>
    </label>
  );
}

function Labelled({ label, hint, children }: Around & { children: (ids: Record<string, string>) => ReactNode }) {
  const id = useId();
  return (
    <div className="grid content-start gap-1.5">
      <label htmlFor={id} className="font-medium">
        {label}
      </label>
      {children(hint ? { id, "aria-describedby": `${id}-hint` } : { id })}
      {hint && (
        <p id={`${id}-hint`} className="text-muted text-xs">
          {hint}
        </p>
      )}
    </div>
  );
}
