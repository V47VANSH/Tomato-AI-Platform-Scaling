import type { Metadata } from "next";

import type { TeamPage } from "@/app/teams/[team]/layout";
import { SettingsEditor } from "@/app/teams/[team]/settings-file/editor";
import { Card } from "@/components/card";
import { PageHead } from "@/components/page-head";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";

export const metadata: Metadata = { title: "Settings as a file" };

export default async function SettingsFilePage({ params }: TeamPage) {
  const { team: id } = await params;
  const path = { path: { team_id: id } };
  const settings = await look((await controlPlane()).GET("/api/teams/{team_id}/settings-file", { params: path }));
  return (
    <>
      <PageHead
        title="Settings as a file"
        about="Keep the settings of your team beside your code, look at a change before it happens, or give another team the same settings."
      />
      <Card
        title={`Settings of ${settings.team}`}
        about="Without any key or password. A part that you delete from the file is left as it is. Each change needs the same right as on its own page."
      >
        <SettingsEditor team={id} name={settings.team ?? ""} settings={settings} />
      </Card>
    </>
  );
}
