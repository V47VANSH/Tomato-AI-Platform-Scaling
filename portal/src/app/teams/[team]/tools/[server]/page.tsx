import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { ServerActions } from "@/app/teams/[team]/tools/[server]/server-actions";
import { MySignIn } from "@/app/teams/[team]/tools/[server]/my-sign-in";
import { ToolsOfServer } from "@/app/teams/[team]/tools/[server]/tools-of-server";
import { Badge } from "@/components/badge";
import { ButtonLink } from "@/components/button";
import { Card } from "@/components/card";
import { CodeCard } from "@/components/code-card";
import { CopyButton } from "@/components/copy-button";
import { Facts } from "@/components/facts";
import { Notice } from "@/components/notice";
import { PageHead } from "@/components/page-head";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, readPlatformRights, Rights } from "@/control-plane/frame";
import type { ToolServer } from "@/control-plane/schema";
import { settings } from "@/settings";
import { DATA_LEVELS } from "@/words/providers";
import { moment } from "@/words/times";
import { adviceFor, writeSetup } from "@/words/tool-setup";
import { stateOfServer, stateOfTool } from "@/words/tools";

export const metadata: Metadata = { title: "MCP server" };

const KINDS = { remote: "MCP server", openapi: "Web service with tools", virtual: "Virtual MCP server" };

type Address = { params: Promise<{ team: string; server: string }> };

/** One server: where programs find it, and its tools. */
export default async function ToolServerPage({ params }: Address) {
  const { team: id, server: server_id } = await params;
  const api = await controlPlane();
  const [{ team, permissions }, platform, known] = await Promise.all([
    readFrame(id),
    readPlatformRights(),
    look(api.GET("/api/teams/{team_id}/tool-servers", { params: { path: { team_id: id } } })),
  ]);
  const seesAll = team.is_platform && platform.has("platform.settings.read");
  const all = seesAll ? await look(api.GET("/api/platform/tool-servers")) : [];
  // The first list also says what this team has. The second one has everything of servers that it does not know.
  const server = [...known, ...all].find((one) => one.id === server_id);
  if (!server) notFound();

  const rights = new Rights(server.is_ours ? permissions : []);
  const may = {
    prepare: rights.has("tools.prepare") && !server.waiting_request, // while somebody decides, it stays as it is
    manage: rights.has("tools.manage"),
    runPlatform: team.is_platform && platform.has("platform.tools.approve"),
  };
  const { word, tone } = stateOfServer(server);
  const address = `${settings.publicGateway}/mcp/${server.name}`;
  return (
    <>
      <PageHead
        title={server.name}
        about={
          <>
            {KINDS[server.kind]} of the team {server.team} <Badge tone={tone}>{word}</Badge>
          </>
        }
        actions={
          <>
            {server.is_ours && <ButtonLink href={`/teams/${id}/things/${server.id}`}>Who may use it</ButtonLink>}
            <ServerActions server={server} choosable={known} may={may} />
          </>
        }
      />
      <NextStep server={server} team={id} />
      {server.sign_in === "person" && <MySignIn server={server} team={id} mayUse={permissions.includes("tools.use")} />}
      <Card title="About it">
        <Facts facts={factsOf(server, address)} />
      </Card>
      <ToolsOfServer server={server} team={id} may={may} />
      <CodeCard
        title="Use it in a program"
        about={`With a key of this team that is made for tools, in TOMATO_API_KEY. Cursor reads the file .cursor/mcp.json, and VS Code .vscode/mcp.json.${adviceFor(server.result_level)}`}
        choiceOf="Program"
        versions={writeSetup(server.name, address)}
      />
    </>
  );
}

function factsOf(server: ToolServer, address: string): [string, React.ReactNode][] {
  const forPrograms = (
    <span className="flex flex-wrap items-center gap-2">
      <code className="break-all">{address}</code>
      <CopyButton text={address} />
    </span>
  );
  const facts: [string, React.ReactNode][] = [["Address for programs", forPrograms]];
  if (server.description) facts.push(["What it is for", server.description]);
  if (server.kind === "virtual") return facts;
  facts.push(["Data up to", DATA_LEVELS[server.data_level].about]);
  facts.push(["Its answers", server.result_level ? DATA_LEVELS[server.result_level].about : "nobody has said it"]);
  if (!server.url) return facts; // where the servers of others are, only they and the Platform team know
  return [
    ...facts,
    ["Where it is", <code key="url">{server.url}</code>],
    [
      "Key",
      server.sign_in === "person"
        ? "everybody has their own"
        : server.has_credential
          ? "kept encrypted"
          : "it needs none",
    ],
    ["More headers", server.header_names.join(", ") || "none"],
    ["Prepared by", server.preparer ?? "somebody who left"],
    [
      server.kind === "openapi" ? "Its document is from" : "Looked at",
      server.looked_at ? moment(server.looked_at) : "never",
    ],
  ];
}

/** What is missing before somebody can use it. */
function NextStep({ server, team }: { server: ToolServer; team: string }) {
  if (server.problem) return <Notice kind="warning">{server.problem}</Notice>;
  if (server.waiting_request) {
    return (
      <Notice>
        Somebody of the Platform team has to decide about it. Until then nobody can change it:{" "}
        <Link href={`/teams/${team}/change-requests`} prefetch={false} className="underline underline-offset-4">
          Change requests
        </Link>
        .
      </Notice>
    );
  }
  if (!server.is_ours || server.kind === "virtual" || !server.enabled) return null;
  if (server.tools.length === 0 && server.sign_in === "person")
    return <Notice>Please sign in first. Then we can ask it for its tools, with your account.</Notice>;
  if (server.tools.every((tool) => !tool.enabled))
    return <Notice>Every tool is off at the beginning. Switch on those that you need.</Notice>;
  if (server.tools.some((tool) => stateOfTool(tool).word === "not approved yet"))
    return <Notice>Nobody can use the new tools before somebody of the Platform team has approved them.</Notice>;
  return null;
}
