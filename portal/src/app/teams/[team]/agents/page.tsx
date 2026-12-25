import type { Metadata } from "next";
import Link from "next/link";

import { addAgent } from "@/app/teams/[team]/agents/actions";
import { WhoCallsWhat } from "@/app/teams/[team]/agents/calls";
import { AboutFields } from "@/app/teams/[team]/agents/fields";
import type { TeamPage } from "@/app/teams/[team]/layout";
import { Badge } from "@/components/badge";
import { ButtonLink } from "@/components/button";
import { Card } from "@/components/card";
import { FormDialog } from "@/components/dialog";
import { Choice, Field } from "@/components/field";
import { NothingHere } from "@/components/nothing-here";
import { PageHead } from "@/components/page-head";
import { Cell, Row, Table } from "@/components/table";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, readMe, Rights } from "@/control-plane/frame";
import type { Agent } from "@/control-plane/schema";
import { stateOfAgent } from "@/words/agents";
import { count } from "@/words/numbers";

export const metadata: Metadata = { title: "Agents" };

export default async function AgentsPage({ params }: TeamPage) {
  const { team: id } = await params;
  const path = { params: { path: { team_id: id } } };
  const api = await controlPlane();
  const [{ team, permissions }, agents] = await Promise.all([
    readFrame(id),
    look(api.GET("/api/teams/{team_id}/agents", path)),
  ]);
  const ours = agents.filter((agent) => agent.is_ours);
  const others = agents.filter((agent) => !agent.is_ours);
  return (
    <>
      <PageHead
        title="Agents"
        about="An agent works on a task by itself: it asks a model, uses tools, and goes on until it has an answer. What it may do is decided here."
        actions={new Rights(permissions).has("agents.edit") && <NewAgent team={id} isPlatform={team.is_platform} />}
      />
      <Card title={`Agents of ${team.name}`} isFlush>
        {ours.length === 0 ? (
          <NothingHere title="This team has no agent yet">
            Something that somebody looks up or writes down every day is a good beginning.
          </NothingHere>
        ) : (
          <Agents label={`Agents of ${team.name}`} agents={ours} team={id} />
        )}
      </Card>
      <WhoCallsWhat agents={ours} team={id} />
      {others.length > 0 && (
        <Card title="From other teams" about="Your team has it, or can ask for it." isFlush>
          <Agents label="From other teams" agents={others} team={id} hasOwners />
        </Card>
      )}
    </>
  );
}

type Parts = { label: string; agents: Agent[]; team: string; hasOwners?: boolean };

function Agents({ label, agents, team, hasOwners = false }: Parts) {
  return (
    <Table
      label={label}
      columns={[
        "Name",
        ...(hasOwners ? ["Team"] : ["Who answers for it"]),
        "State",
        ...(hasOwners ? [] : [{ name: "Runs in 30 days", isNumber: true }]),
        { name: "Actions", isHidden: true },
      ]}
    >
      {agents.map((agent) => (
        <Row key={agent.id}>
          <Cell isWide>
            {agent.is_ours ? (
              <Link
                href={`/teams/${team}/agents/${agent.id}`}
                prefetch={false}
                className="font-medium underline-offset-4 hover:underline"
              >
                {agent.title}
              </Link>
            ) : (
              <span className="font-medium">{agent.title}</span>
            )}
            <span className="text-muted block text-xs">{agent.description || agent.name}</span>
          </Cell>
          <Cell>{hasOwners ? agent.team : (agent.owner ?? <Badge tone="warning">nobody</Badge>)}</Cell>
          <Cell>
            <Badge tone={stateOfAgent(agent).tone}>{stateOfAgent(agent).word}</Badge>
          </Cell>
          {!hasOwners && <Cell isNumber>{count(agent.runs)}</Cell>}
          <Cell>
            <div className="flex justify-end">
              {agent.is_mine && agent.is_live && !agent.is_disabled && (
                <ButtonLink isSmall href={`/teams/${team}/agents/${agent.id}/talk`} aria-label={`Ask: ${agent.title}`}>
                  Ask
                </ButtonLink>
              )}
              {!agent.is_mine && <span className="text-muted text-xs">not for you</span>}
            </div>
          </Cell>
        </Row>
      ))}
    </Table>
  );
}

async function NewAgent({ team, isPlatform }: { team: string; isPlatform: boolean }) {
  const path = { params: { path: { team_id: team } } };
  const api = await controlPlane();
  const [me, people, roles] = await Promise.all([
    readMe(),
    look(api.GET("/api/teams/{team_id}/members", path)),
    look(api.GET("/api/teams/{team_id}/roles", path)),
  ]);
  return (
    <FormDialog
      open="New agent"
      look="main"
      title="New agent"
      about="First who it is. Then you write what it does, and try it."
      change={addAgent.bind(null, team)}
      submit="Go on"
    >
      <Field
        label="Name"
        name="name"
        placeholder="morning-news"
        pattern="[a-z0-9]+(-[a-z0-9]+)*"
        title="Small letters, digits and single dashes, like morning-news"
        maxLength={60}
        hint={`For programs. It never changes.${isPlatform ? "" : " The name of your team is put in front."}`}
        required
      />
      <AboutFields maker={me.id} people={people} roles={roles} />
      <Choice
        label="Where it runs"
        name="where"
        hint="One that runs elsewhere comes with a key. Here it gets an owner, its rights, and an off switch."
      >
        <option value="here">Here. We build it together in the console</option>
        <option value="elsewhere">Elsewhere, as a program of our own</option>
      </Choice>
    </FormDialog>
  );
}
