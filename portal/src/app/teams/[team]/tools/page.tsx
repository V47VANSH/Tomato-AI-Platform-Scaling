import type { Metadata } from "next";

import type { TeamPage } from "@/app/teams/[team]/layout";
import { ChoiceOfServer } from "@/app/teams/[team]/tools/choice-of-server";
import { readServers } from "@/app/teams/[team]/tools/read-servers";
import { Servers } from "@/app/teams/[team]/tools/servers";
import { ButtonLink } from "@/components/button";
import { Card } from "@/components/card";
import { NothingHere } from "@/components/nothing-here";
import { PageHead } from "@/components/page-head";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import type { ToolServer } from "@/control-plane/schema";

export const metadata: Metadata = { title: "MCP servers" };

const isReal = ({ kind }: ToolServer) => kind !== "virtual"; // those have a page of their own

export default async function ToolsPage({ params }: TeamPage) {
  const { team: id } = await params;
  const { team, mayPrepare, ...all } = await readServers(id);
  const [ours, known, hidden] = [all.ours.filter(isReal), all.known.filter(isReal), all.hidden.filter(isReal)];
  const api = await controlPlane();
  const choices = mayPrepare
    ? await look(api.GET("/api/teams/{team_id}/known-tool-servers", { params: { path: { team_id: id } } }))
    : [];
  return (
    <>
      <PageHead
        title="MCP servers"
        about="Tools for models: look something up, or change something in another system. Programs reach all of them through the gateway, with one key, and see only what they may use."
        actions={
          mayPrepare && (
            <ButtonLink href={`/teams/${id}/tools/new`} look="main">
              Add MCP server
            </ButtonLink>
          )
        }
      />
      <Card title={`MCP servers of ${team.name}`} isFlush>
        {ours.length === 0 ? (
          <NothingHere title="This team has no MCP server of its own">
            {mayPrepare
              ? "Choose a known one below, or add the address of your own."
              : "Somebody who may add tools can do it here."}
          </NothingHere>
        ) : (
          <Servers label={`MCP servers of ${team.name}`} servers={ours} team={id} />
        )}
      </Card>
      {known.length > 0 && (
        <Card title="From other teams" about="Your team has these tools, or can ask for them." isFlush>
          <Servers label="From other teams" servers={known} team={id} hasOwners />
        </Card>
      )}
      {hidden.length > 0 && (
        <Card title="MCP servers of all other teams" isFlush>
          <Servers label="MCP servers of all other teams" servers={hidden} team={id} hasOwners />
        </Card>
      )}
      {mayPrepare && (
        <Card title="Known MCP servers" about="Choose one, and its address is filled in already.">
          <ChoiceOfServer team={id} choices={choices} />
        </Card>
      )}
    </>
  );
}
