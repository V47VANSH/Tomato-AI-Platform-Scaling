import type { Metadata } from "next";

import { Keys } from "@/app/teams/[team]/keys/keys";
import { Teams } from "@/app/teams/[team]/keys/teams";
import type { TeamPage } from "@/app/teams/[team]/layout";
import { PageHead } from "@/components/page-head";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, readMe, readPlatformRights, Rights } from "@/control-plane/frame";

export const metadata: Metadata = { title: "Teams and keys" };

export default async function KeysPage({ params }: TeamPage) {
  const { team: id } = await params;
  const api = await controlPlane();
  const path = { params: { path: { team_id: id } } };
  const [{ team, permissions }, me, keys, roles, platform] = await Promise.all([
    readFrame(id),
    readMe(),
    look(api.GET("/api/teams/{team_id}/keys", path)),
    look(api.GET("/api/teams/{team_id}/roles", path)),
    readPlatformRights(),
  ]);
  const rights = new Rights(permissions);
  const seesTeams = team.is_platform && platform.has("platform.settings.read");
  const [teams, accounts] = seesTeams
    ? await Promise.all([look(api.GET("/api/platform/teams")), look(api.GET("/api/platform/accounts"))])
    : [[], []];

  return (
    <>
      <PageHead
        title="Teams and keys"
        about="A key is shown once, when it is made. A new or a revoked one counts within a second."
      />
      {seesTeams && <Teams teams={teams} people={accounts.filter((one) => !one.is_disabled)} rights={platform} />}
      <Keys
        team={id}
        me={me.id}
        keys={keys}
        roles={roles}
        mayManage={rights.has("application_keys.manage")}
        mayHaveOwn={rights.has("development_keys.create")}
      />
    </>
  );
}
