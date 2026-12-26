import type { Metadata } from "next";

import { Applications } from "@/app/teams/[team]/keys/applications";
import { CompanyRules } from "@/app/teams/[team]/keys/company-rules";
import { Keys } from "@/app/teams/[team]/keys/keys";
import type { TeamPage } from "@/app/teams/[team]/layout";
import { CodeCard } from "@/components/code-card";
import { PageHead } from "@/components/page-head";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, readMe, readPlatformRights, Rights } from "@/control-plane/frame";
import { settings } from "@/settings";
import { writeSetup } from "@/words/tool-setup";

export const metadata: Metadata = { title: "Applications and API keys" };

export default async function KeysPage({ params }: TeamPage) {
  const { team: id } = await params;
  const api = await controlPlane();
  const path = { params: { path: { team_id: id } } };
  const [{ team, role, permissions }, me, applications, keys, roles, people, rules, platform] = await Promise.all([
    readFrame(id),
    readMe(),
    look(api.GET("/api/teams/{team_id}/applications", path)),
    look(api.GET("/api/teams/{team_id}/keys", path)),
    look(api.GET("/api/teams/{team_id}/roles", path)),
    look(api.GET("/api/teams/{team_id}/members", path)),
    look(api.GET("/api/teams/{team_id}/key-rules", path)),
    readPlatformRights(),
  ]);
  const rights = new Rights(permissions);
  const mayManage = rights.has("application_keys.manage");
  const mayHaveReports = role !== null && rights.has("report_keys.create");
  return (
    <>
      <PageHead
        title="Applications and API keys"
        about="An application is a program that asks through the gateway. It has a key for each environment. A key is shown once, and a new or a stopped one counts within a second."
      />
      <Applications team={id} applications={applications} people={people} mayManage={mayManage} />
      <Keys
        team={id}
        me={me.id}
        keys={keys}
        applications={applications.filter((one) => !one.is_disabled)}
        roles={roles}
        rules={rules}
        mayManage={mayManage}
        mayHaveOwn={rights.has("development_keys.create")}
        mayHaveReports={mayHaveReports}
        isPlatform={team.is_platform}
      />
      {mayHaveReports && (
        <CodeCard
          title="Ask your assistant about the numbers"
          about="With a report key in TOMATO_API_KEY, your program can answer questions such as “which model was the slowest yesterday?”"
          choiceOf="Program"
          versions={writeSetup("tomato", `${settings.publicGateway}/mcp/tomato`)}
        />
      )}
      {team.is_platform && <CompanyRules rules={rules} mayEdit={platform.has("platform.teams.manage")} />}
    </>
  );
}
