import type { ReactNode } from "react";

import { Logo } from "@/components/logo";

/** A page without the menu: one small card in the middle. */
export function Centre({ title, about, children }: { title: string; about?: ReactNode; children: ReactNode }) {
  return (
    <main className="grid min-h-dvh place-items-center p-4">
      <div className="border-line bg-surface w-full max-w-sm rounded-2xl border p-7 shadow-sm">
        <Logo size={36} />
        <h1 className="mt-4 text-lg font-semibold tracking-tight">{title}</h1>
        {about && <div className="text-muted mt-1">{about}</div>}
        <div className="mt-6">{children}</div>
      </div>
    </main>
  );
}
