import type { Metadata } from "next";

import type { TeamPage } from "@/app/teams/[team]/layout";
import { Accounts } from "@/app/teams/[team]/people/accounts";
import { removeRole, removeSharedRole, saveRole, saveSharedRole } from "@/app/teams/[team]/people/actions";
import { People } from "@/app/teams/[team]/people/people";
import { Roles } from "@/app/teams/[team]/people/roles";
import { AdminsFromThePlatform } from "@/components/admins-from-the-platform";
import { PageHead } from "@/components/page-head";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, readMe, readPlatformRights, Rights } from "@/control-plane/frame";

export const metadata: Metadata = { title: "People and roles" };

export default async function PeoplePage({ params }: TeamPage) {
  const { team: id } = await params;
  const api = await controlPlane();
  const path = { params: { path: { team_id: id } } };
  const [frame, me, members, roles, meanings] = await Promise.all([
    readFrame(id),
    readMe(),
    look(api.GET("/api/teams/{team_id}/members", path)),
    look(api.GET("/api/teams/{team_id}/roles", path)),
    look(api.GET("/api/permissions")),
  ]);
  const { team, permissions } = frame;
  const rights = new Rights(permissions);
  const platform = await readPlatformRights();
  const seesPlatform = team.is_platform && platform.has("platform.settings.read");
  const [accounts, shared] = seesPlatform
    ? await Promise.all([look(api.GET("/api/platform/accounts")), look(api.GET("/api/platform/roles"))])
    : [[], []];

  return (
    <>
      <AdminsFromThePlatform frame={frame} />
      <PageHead
        title="People and roles"
        about="Everybody has one role in a team, and the role says what they may do. A change counts at their next click."
      />
      <People team={id} me={me.id} people={members} roles={roles} mayManage={rights.has("members.manage")} />
      <Roles
        title="Roles"
        about="The default roles are the same in every team and never change. Make one of your own if none of them fits."
        roles={roles}
        meanings={meanings.filter((one) => !one.is_platform || team.is_platform)}
        mayManage={rights.has("roles.manage")}
        save={saveRole.bind(null, id)}
        remove={removeRole.bind(null, id)}
      />
      {seesPlatform && (
        <>
          <Accounts accounts={accounts} me={me.id} mayManage={platform.has("platform.people.manage")} />
          <Roles
            title="Roles for all teams"
            about="Every team can use them, and only the Platform team can change them."
            roles={shared.filter((role) => !role.is_default)}
            meanings={meanings.filter((one) => !one.is_platform)}
            mayManage={platform.has("platform.teams.manage")}
            save={saveSharedRole}
            remove={removeSharedRole}
            isOfThePlatform
          />
        </>
      )}
    </>
  );
}
