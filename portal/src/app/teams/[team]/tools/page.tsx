import type { Metadata } from "next";
import Link from "next/link";

import type { TeamPage } from "@/app/teams/[team]/layout";
import { addServer, addVirtualServer } from "@/app/teams/[team]/tools/actions";
import { ChoiceOfTools, DescriptionField, NameField, ServerFields } from "@/app/teams/[team]/tools/fields";
import { Badge } from "@/components/badge";
import { Card } from "@/components/card";
import { FormDialog } from "@/components/dialog";
import { NothingHere } from "@/components/nothing-here";
import { PageHead } from "@/components/page-head";
import { Cell, Row, Table } from "@/components/table";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, readPlatformRights, Rights } from "@/control-plane/frame";
import type { ToolServer } from "@/control-plane/schema";
import { stateOfServer } from "@/words/tools";

export const metadata: Metadata = { title: "Tools" };

export default async function ToolsPage({ params }: TeamPage) {
  const { team: id } = await params;
  const api = await controlPlane();
  const [{ team, permissions }, platform, servers] = await Promise.all([
    readFrame(id),
    readPlatformRights(),
    look(api.GET("/api/teams/{team_id}/tool-servers", { params: { path: { team_id: id } } })),
  ]);
  const seesAll = team.is_platform && platform.has("platform.settings.read");
  const all = seesAll ? await look(api.GET("/api/platform/tool-servers")) : [];
  const ours = servers.filter((server) => server.is_ours);
  const known = servers.filter((server) => !server.is_ours);
  const hidden = all.filter((server) => !servers.some((one) => one.id === server.id));
  const inFront = team.is_platform ? "" : `${team.slug}-`;
  return (
    <>
      <PageHead
        title="Tools"
        about="What models can do besides talking: look something up, or change something in another system. Programs reach all of it at one address, with one key, and see only what they may use."
        actions={
          new Rights(permissions).has("tools.prepare") && (
            <>
              <FormDialog
                open="New virtual server"
                title="New virtual server"
                about="A choice of tools that your team has, under one address. Whoever may use it gets all of them."
                change={addVirtualServer.bind(null, id)}
                submit="Add"
              >
                <NameField inFront={inFront} placeholder="support-tools" />
                <DescriptionField />
                <ChoiceOfTools servers={servers} />
              </FormDialog>
              <FormDialog
                open="New tool server"
                look="main"
                title="New tool server"
                about="We ask it for its tools. Then you choose which ones are on, and somebody of the Platform team approves them."
                change={addServer.bind(null, id)}
                submit="Add"
              >
                <NameField inFront={inFront} placeholder="order-system" />
                <DescriptionField />
                <ServerFields />
              </FormDialog>
            </>
          )
        }
      />
      <Card title={`Tool servers of ${team.name}`} isFlush>
        {ours.length === 0 ? (
          <NothingHere title="This team has no tool server of its own">
            Add one that speaks MCP, the common language of tools for models.
          </NothingHere>
        ) : (
          <Servers label={`Tool servers of ${team.name}`} servers={ours} team={id} />
        )}
      </Card>
      {known.length > 0 && (
        <Card title="From other teams" about="Your team has these tools, or can ask for them." isFlush>
          <Servers label="From other teams" servers={known} team={id} hasOwners />
        </Card>
      )}
      {hidden.length > 0 && (
        <Card title="Tool servers of all other teams" isFlush>
          <Servers label="Tool servers of all other teams" servers={hidden} team={id} hasOwners />
        </Card>
      )}
    </>
  );
}

type Parts = { label: string; servers: ToolServer[]; team: string; hasOwners?: boolean };

function Servers({ label, servers, team, hasOwners = false }: Parts) {
  return (
    <Table
      label={label}
      columns={[
        "Name",
        ...(hasOwners ? ["Team"] : []),
        "What it is for",
        "State",
        { name: "Tools", isNumber: true },
        { name: "For you", isNumber: true },
      ]}
    >
      {servers.map((server) => {
        const { word, tone } = stateOfServer(server);
        return (
          <Row key={server.id}>
            <Cell>
              <Link
                href={`/teams/${team}/tools/${server.id}`}
                prefetch={false}
                className="font-mono font-medium underline-offset-4 hover:underline"
              >
                {server.name}
              </Link>
              {server.kind === "virtual" && <span className="text-muted block text-xs">virtual</span>}
            </Cell>
            {hasOwners && <Cell>{server.team}</Cell>}
            <Cell isWide>
              {server.description}
              {server.url && <span className="text-muted block text-xs break-all">{server.url}</span>}
            </Cell>
            <Cell>
              <Badge tone={tone}>{word}</Badge>
            </Cell>
            <Cell isNumber>{server.tools.length}</Cell>
            <Cell isNumber>{server.tools.filter((tool) => tool.is_mine).length}</Cell>
          </Row>
        );
      })}
    </Table>
  );
}
