import type { Metadata } from "next";

import { Applications } from "@/app/teams/[team]/keys/applications";
import { Keys } from "@/app/teams/[team]/keys/keys";
import type { TeamPage } from "@/app/teams/[team]/layout";
import { PageHead } from "@/components/page-head";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, readMe, Rights } from "@/control-plane/frame";

export const metadata: Metadata = { title: "Applications and keys" };

export default async function KeysPage({ params }: TeamPage) {
  const { team: id } = await params;
  const api = await controlPlane();
  const path = { params: { path: { team_id: id } } };
  const [{ permissions }, me, applications, keys, roles, people] = await Promise.all([
    readFrame(id),
    readMe(),
    look(api.GET("/api/teams/{team_id}/applications", path)),
    look(api.GET("/api/teams/{team_id}/keys", path)),
    look(api.GET("/api/teams/{team_id}/roles", path)),
    look(api.GET("/api/teams/{team_id}/members", path)),
  ]);
  const rights = new Rights(permissions);
  const mayManage = rights.has("application_keys.manage");
  return (
    <>
      <PageHead
        title="Applications and keys"
        about="An application is a program that asks through the gateway. It has a key for each environment. A key is shown once, and a new or a stopped one counts within a second."
      />
      <Applications team={id} applications={applications} people={people} mayManage={mayManage} />
      <Keys
        team={id}
        me={me.id}
        keys={keys}
        applications={applications.filter((one) => !one.is_disabled)}
        roles={roles}
        mayManage={mayManage}
        mayHaveOwn={rights.has("development_keys.create")}
      />
    </>
  );
}
