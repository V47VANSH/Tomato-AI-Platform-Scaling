"use client";

import { Headset, LoaderCircle, type LucideIcon } from "lucide-react";
import Link, { useLinkStatus } from "next/link";
import { usePathname } from "next/navigation";

import { pageOf, PAGES } from "@/components/frame/pages";

type Props = { team: string; isPlatform: boolean; hasSupportChat: boolean };

export function Menu({ team, isPlatform, hasSupportChat }: Props) {
  const current = pageOf(usePathname());
  const groups = PAGES.filter(({ isOfThePlatform }) => isPlatform || !isOfThePlatform);
  return (
    <nav aria-label="Pages" className="grid gap-5 px-3">
      {groups.map(({ group, pages }) => (
        <div key={group}>
          <h2 className="text-muted px-2.5 pb-1.5 text-xs font-medium">{group}</h2>
          <ul className="grid gap-0.5">
            {pages.map(({ path, name, Icon }) => {
              const isHere = path === current;
              const look = isHere ? "bg-accent-soft font-medium text-accent" : "text-ink hover:bg-raised";
              return (
                <li key={path}>
                  <Link
                    href={`/teams/${team}/${path}`}
                    prefetch={false} // else every page would ask for all the others too
                    aria-current={isHere ? "page" : undefined}
                    className={`flex h-8 items-center gap-2.5 rounded-lg px-2.5 ${look}`}
                  >
                    <Sign Icon={Icon} isHere={isHere} />
                    {name}
                  </Link>
                </li>
              );
            })}
          </ul>
        </div>
      ))}
      {hasSupportChat && (
        <div>
          <h2 className="text-muted px-2.5 pb-1.5 text-xs font-medium">For customers</h2>
          <a
            href="/support"
            target="_blank"
            className="text-ink hover:bg-raised flex h-8 items-center gap-2.5 rounded-lg px-2.5"
          >
            <Headset className="text-muted size-4" aria-hidden="true" />
            Support chat
          </a>
        </div>
      )}
    </nav>
  );
}

/** The picture of a page, and while that page is on its way, a turning circle. */
function Sign({ Icon, isHere }: { Icon: LucideIcon; isHere: boolean }) {
  const { pending: isLoading } = useLinkStatus();
  if (isLoading) return <LoaderCircle className="size-4 animate-spin" aria-hidden="true" />;
  return <Icon className={`size-4 ${isHere ? "" : "text-muted"}`} aria-hidden="true" />;
}
