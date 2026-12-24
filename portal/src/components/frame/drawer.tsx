"use client";

import { Menu as MenuIcon } from "lucide-react";
import { usePathname } from "next/navigation";
import { type ReactNode, useEffect, useRef } from "react";

import { Logo } from "@/components/logo";

/** The menu: always there on a wide screen, and behind a button on a narrow one. */
export function Drawer({ children }: { children: ReactNode }) {
  const drawer = useRef<HTMLElement>(null);
  const address = usePathname();
  useEffect(() => {
    if (drawer.current?.matches(":popover-open")) drawer.current.hidePopover(); // a page was chosen
  }, [address]);

  return (
    <>
      <header className="border-line bg-surface sticky top-0 z-10 flex h-14 items-center gap-2 border-b px-4 lg:hidden">
        <button
          type="button"
          popoverTarget="menu"
          aria-label="Open the menu"
          className="hover:bg-raised rounded-lg p-2"
        >
          <MenuIcon className="size-5" aria-hidden="true" />
        </button>
        <Logo size={22} />
        <span className="font-semibold tracking-tight">Tomato AI Platform</span>
      </header>
      <aside
        ref={drawer}
        id="menu"
        popover="auto"
        className="border-line bg-surface text-ink fixed inset-y-0 left-0 m-0 h-dvh max-h-none w-64 flex-col border-0 border-r p-0 open:flex lg:flex"
      >
        {children}
      </aside>
    </>
  );
}
