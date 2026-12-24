import { LogOut, Monitor, Moon, Sun } from "lucide-react";
import Link from "next/link";

import { signOutHere } from "@/app/sign-in/actions";
import { chooseTheme } from "@/components/frame/actions";
import type { Theme } from "@/components/theme";
import type { Me } from "@/control-plane/schema";

const THEMES = [
  { theme: "", name: "Like the system", Icon: Monitor },
  { theme: "light", name: "Light", Icon: Sun },
  { theme: "dark", name: "Dark", Icon: Moon },
];

/** Who is signed in, at the bottom of the menu. */
export function Account({ me, theme }: { me: Me; theme: Theme }) {
  return (
    <div className="border-line grid gap-2 border-t p-3">
      <div className="px-2.5">
        <p className="truncate font-medium">{me.name}</p>
        <p className="text-muted truncate text-xs">{me.email}</p>
      </div>
      <div className="flex items-center justify-between px-1">
        <form action={chooseTheme} className="flex" role="group" aria-label="Colours">
          {THEMES.map(({ theme: value, name, Icon }) => (
            <button
              key={value}
              name="theme"
              value={value}
              title={name}
              aria-label={name}
              aria-pressed={(theme ?? "") === value}
              className="text-muted hover:bg-raised hover:text-ink aria-pressed:bg-raised aria-pressed:text-ink grid size-7 place-items-center rounded-md"
            >
              <Icon className="size-3.5" aria-hidden="true" />
            </button>
          ))}
        </form>
        <form action={signOutHere} className="flex items-center">
          <Link
            href="/new-password"
            prefetch={false}
            className="text-muted hover:text-ink rounded-md px-1.5 py-1 text-xs"
          >
            Password
          </Link>
          <button className="text-muted hover:bg-raised hover:text-ink flex h-7 items-center gap-1.5 rounded-md px-1.5 text-xs whitespace-nowrap">
            <LogOut className="size-3.5" aria-hidden="true" />
            Sign out
          </button>
        </form>
      </div>
    </div>
  );
}
