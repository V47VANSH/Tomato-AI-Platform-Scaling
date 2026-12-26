"use client";

import { ChevronRight, CircleHelp } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";

import { PAGES } from "@/components/frame/pages";
import { HELP } from "@/words/help";

const NAMES = new Map(PAGES.flatMap(({ pages }) => pages.map(({ path, name }) => [path, name])));

/** The steps of the page that is open. Only pages of the menu have them, and not the page of one single thing. */
export function HowItWorks() {
  const [, , team, page, ...more] = usePathname().split("/"); // "/teams/0199/routes"
  const steps = page && more.length === 0 ? HELP[page] : undefined;
  if (!steps) return null;
  return (
    <details key={page} className="group border-line bg-surface rounded-xl border">
      <summary className="flex cursor-pointer list-none items-center gap-2 px-5 py-3 font-medium">
        <CircleHelp className="text-accent size-4" aria-hidden="true" />
        How it works
        <ChevronRight
          className="text-muted ml-auto size-4 transition-transform group-open:rotate-90"
          aria-hidden="true"
        />
      </summary>
      <ol className="border-line grid list-decimal gap-2 border-t py-4 pr-5 pl-10">
        {steps.map(({ text, page: where }) => (
          <li key={text} className="max-w-3xl pl-1 text-pretty">
            {text}{" "}
            {where && (
              <Link href={`/teams/${team}/${where}`} prefetch={false} className="underline underline-offset-4">
                {NAMES.get(where)}
              </Link>
            )}
          </li>
        ))}
      </ol>
    </details>
  );
}
