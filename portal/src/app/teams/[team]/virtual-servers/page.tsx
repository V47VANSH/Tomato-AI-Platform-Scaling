import type { Metadata } from "next";

import type { TeamPage } from "@/app/teams/[team]/layout";
import { addVirtualServer } from "@/app/teams/[team]/tools/actions";
import { ChoiceOfTools, DescriptionField, NameField } from "@/app/teams/[team]/tools/fields";
import { readServers } from "@/app/teams/[team]/tools/read-servers";
import { Servers } from "@/app/teams/[team]/tools/servers";
import { ButtonLink } from "@/components/button";
import { Card } from "@/components/card";
import { FormDialog } from "@/components/dialog";
import { NothingHere } from "@/components/nothing-here";
import { PageHead } from "@/components/page-head";
import type { ToolServer } from "@/control-plane/schema";
import { works } from "@/words/tools";

export const metadata: Metadata = { title: "Virtual MCP servers" };

const isVirtual = ({ kind }: ToolServer) => kind === "virtual";

/** Chosen tools of several servers under one address. */
export default async function VirtualServersPage({ params }: TeamPage) {
  const { team: id } = await params;
  const { team, mayPrepare, servers, ...all } = await readServers(id);
  const ours = all.ours.filter(isVirtual);
  const others = [...all.known, ...all.hidden].filter(isVirtual);
  const hasTools = servers.some(
    (server) => !isVirtual(server) && server.enabled && server.tools.some((tool) => tool.has_team && works(tool)),
  );
  return (
    <>
      <PageHead
        title="Virtual MCP servers"
        about="Chosen tools of several MCP servers under one address. An agent or a program then sees what it needs, and nothing else."
        actions={
          mayPrepare &&
          hasTools && (
            <FormDialog
              open="New virtual MCP server"
              title="New virtual MCP server"
              about="A choice of tools that your team has, under one address. Whoever may use it gets all of them."
              change={addVirtualServer.bind(null, id)}
              submit="Add"
              look="main"
            >
              <NameField inFront={team.is_platform ? "" : `${team.slug}-`} placeholder="support-tools" />
              <DescriptionField />
              <ChoiceOfTools servers={servers} />
            </FormDialog>
          )
        }
      />
      <Card title={`Virtual MCP servers of ${team.name}`} isFlush>
        {ours.length > 0 ? (
          <Servers label={`Virtual MCP servers of ${team.name}`} servers={ours} team={id} />
        ) : (
          <NothingHere title="No virtual MCP server yet">
            {hasTools ? (
              "Choose tools of your MCP servers, and give the choice a name."
            ) : (
              <span className="grid justify-items-center gap-3">
                It is made from approved tools of MCP servers, and your team has none yet.
                <ButtonLink href={`/teams/${id}/tools`}>MCP servers</ButtonLink>
              </span>
            )}
          </NothingHere>
        )}
      </Card>
      {others.length > 0 && (
        <Card title="From other teams" isFlush>
          <Servers label="From other teams" servers={others} team={id} hasOwners />
        </Card>
      )}
    </>
  );
}
