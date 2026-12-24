import { CircleAlert, Info, TriangleAlert } from "lucide-react";
import type { ReactNode } from "react";

const KINDS = {
  info: { look: "border-info/30 bg-info-soft text-info", Icon: Info },
  warning: { look: "border-warning/30 bg-warning-soft text-warning", Icon: TriangleAlert },
  bad: { look: "border-bad/30 bg-bad-soft text-bad", Icon: CircleAlert },
};

/** A sentence that somebody must not miss. A bad one is read out at once by a screen reader. */
export function Notice({ kind = "info", children }: { kind?: keyof typeof KINDS; children: ReactNode }) {
  const { look, Icon } = KINDS[kind];
  return (
    <div role={kind === "bad" ? "alert" : "note"} className={`flex gap-2.5 rounded-lg border px-3.5 py-2.5 ${look}`}>
      <Icon className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
      <div className="min-w-0">{children}</div>
    </div>
  );
}
