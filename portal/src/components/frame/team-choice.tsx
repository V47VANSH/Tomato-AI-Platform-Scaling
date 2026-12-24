"use client";

import { Check, ChevronsUpDown } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useRef } from "react";

import { pageOf } from "@/components/frame/pages";
import type { TeamName } from "@/control-plane/schema";

/** The team that every page is about. Choosing another one stays on the same page. */
export function TeamChoice({ current, teams }: { current: { id: string; name: string }; teams: TeamName[] }) {
  const list = useRef<HTMLDivElement>(null);
  const page = pageOf(usePathname());
  return (
    <div className="px-3">
      <button
        type="button"
        popoverTarget="teams"
        className="border-line bg-surface hover:bg-raised flex h-11 w-full items-center gap-2.5 rounded-lg border px-2.5 text-left"
      >
        <TeamSign name={current.name} />
        <span className="min-w-0 flex-1 truncate font-medium">
          <span className="sr-only">Team: </span>
          {current.name}
        </span>
        <ChevronsUpDown className="text-muted size-4 shrink-0" aria-hidden="true" />
      </button>
      <div
        ref={list}
        id="teams"
        popover="auto"
        className="border-line bg-surface text-ink fixed top-28 left-3 m-0 max-h-96 w-64 overflow-y-auto rounded-xl border p-1.5 shadow-lg"
      >
        <p className="text-muted px-2.5 py-1.5 text-xs">Your teams</p>
        <ul>
          {teams.map((team) => (
            <li key={team.id}>
              <Link
                href={`/teams/${team.id}/${page}`}
                prefetch={false}
                onClick={() => list.current?.hidePopover()}
                className="hover:bg-raised flex h-9 items-center gap-2.5 rounded-lg px-2.5"
              >
                <TeamSign name={team.name} />
                <span className="min-w-0 flex-1 truncate">{team.name}</span>
                {team.id === current.id && <Check className="text-accent size-4" aria-label="chosen" />}
              </Link>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

function TeamSign({ name }: { name: string }) {
  return (
    <span
      aria-hidden="true"
      className="bg-raised text-muted grid size-6 shrink-0 place-items-center rounded-md text-xs font-semibold"
    >
      {name.slice(0, 1).toUpperCase()}
    </span>
  );
}
