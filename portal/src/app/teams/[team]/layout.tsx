import type { Metadata } from "next";
import { cookies } from "next/headers";
import type { ReactNode } from "react";

import { Account } from "@/components/frame/account";
import { Drawer } from "@/components/frame/drawer";
import { Menu } from "@/components/frame/menu";
import { TeamChoice } from "@/components/frame/team-choice";
import { Logo } from "@/components/logo";
import { Notice } from "@/components/notice";
import { readTheme, THEME_COOKIE } from "@/components/theme";
import { readFrame, readMe } from "@/control-plane/frame";

export type TeamPage = { params: Promise<{ team: string }> };

export async function generateMetadata({ params }: TeamPage): Promise<Metadata> {
  const { team } = await readFrame((await params).team);
  return { title: { default: team.name, template: `%s · ${team.name} · Tomato AI Platform` } };
}

export default async function TeamLayout({ params, children }: TeamPage & { children: ReactNode }) {
  const { team: id } = await params;
  const [me, frame] = await Promise.all([readMe(), readFrame(id)]);
  const theme = readTheme((await cookies()).get(THEME_COOKIE)?.value);
  return (
    <div className="lg:pl-64">
      <a
        href="#page"
        className="bg-surface sr-only z-20 rounded-lg px-3 py-2 focus:not-sr-only focus:absolute focus:top-2 focus:left-2"
      >
        Skip the menu
      </a>
      <Drawer>
        <div className="flex h-14 shrink-0 items-center gap-2.5 px-5">
          <Logo size={24} />
          <span className="font-semibold tracking-tight">Tomato AI Platform</span>
        </div>
        <TeamChoice current={frame.team} teams={me.teams} />
        <div className="min-h-0 flex-1 overflow-y-auto py-5">
          <Menu team={id} />
        </div>
        <Account me={me} theme={theme} />
      </Drawer>
      <main id="page" className="mx-auto grid max-w-7xl gap-6 px-4 py-6 sm:px-8 lg:py-8">
        {frame.role === null && (
          <Notice>
            You are looking at <strong>{frame.team.name}</strong> as a member of the Platform team. You are not in this
            team, so you cannot change its settings or read the text of its messages.
          </Notice>
        )}
        {frame.admins_from_the_platform.map(({ person, by, at }) => (
          <Notice key={person + at} kind="warning">
            {person} was made an admin of this team by {by} of the Platform team.
          </Notice>
        ))}
        {children}
      </main>
    </div>
  );
}
