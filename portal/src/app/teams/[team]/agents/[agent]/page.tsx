import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { changeAgent, saveAgent } from "@/app/teams/[team]/agents/actions";
import { Runs } from "@/app/teams/[team]/agents/[agent]/runs";
import { Timetable } from "@/app/teams/[team]/agents/[agent]/timetable";
import { Versions } from "@/app/teams/[team]/agents/[agent]/versions";
import { AboutFields } from "@/app/teams/[team]/agents/fields";
import { Badge } from "@/components/badge";
import { ButtonLink } from "@/components/button";
import { Card } from "@/components/card";
import { CodeCard } from "@/components/code-card";
import { FormDialog } from "@/components/dialog";
import { Facts } from "@/components/facts";
import { Notice } from "@/components/notice";
import { PageHead } from "@/components/page-head";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, Rights } from "@/control-plane/frame";
import type { Agent } from "@/control-plane/schema";
import { settings } from "@/settings";
import { stateOfAgent, writeAgentCode } from "@/words/agents";

export const metadata: Metadata = { title: "Agent" };

export type AgentAddress = { params: Promise<{ team: string; agent: string }> };

/** One agent of this team: what it is, its versions, when it runs by itself, and what it did. */
export default async function AgentPage({ params }: AgentAddress) {
  const { team: team_id, agent: agent_id } = await params;
  const path = { team_id, agent_id };
  const api = await controlPlane();
  const [{ permissions }, agents, inside, runs, roles, people] = await Promise.all([
    readFrame(team_id),
    look(api.GET("/api/teams/{team_id}/agents", { params: { path: { team_id } } })),
    look(api.GET("/api/teams/{team_id}/agents/{agent_id}", { params: { path } })),
    look(api.GET("/api/teams/{team_id}/agents/{agent_id}/runs", { params: { path } })),
    look(api.GET("/api/teams/{team_id}/roles", { params: { path: { team_id } } })),
    look(api.GET("/api/teams/{team_id}/members", { params: { path: { team_id } } })),
  ]);
  const agent = agents.find((one) => one.id === agent_id);
  if (!agent) notFound();
  const rights = new Rights(permissions);
  const mayEdit = rights.has("agents.edit");
  const about = { title: agent.title, description: agent.description, ...inside };
  const state = stateOfAgent(agent);
  return (
    <>
      <PageHead
        title={agent.title}
        about={
          <>
            {agent.description || "An agent of this team"} <Badge tone={state.tone}>{state.word}</Badge>
          </>
        }
        actions={
          <>
            <ButtonLink href={`/teams/${team_id}/things/${agent_id}`}>Who may use it</ButtonLink>
            {mayEdit && (
              <>
                <FormDialog
                  open="Change"
                  title={`Change ${agent.title}`}
                  change={changeAgent.bind(null, path, agent.is_disabled)}
                  submit="Save"
                >
                  <AboutFields agent={about} people={people} roles={roles} />
                </FormDialog>
                <OnOff path={path} agent={agent} owner_id={inside.owner_id} role_id={inside.role_id} />
              </>
            )}
            {agent.is_live && !agent.is_disabled && (
              <ButtonLink look="main" href={`/teams/${team_id}/agents/${agent_id}/talk`}>
                Ask it
              </ButtonLink>
            )}
          </>
        }
      />
      {!agent.owner && <Notice kind="warning">Nobody answers for this agent yet. “Change” sets it.</Notice>}
      <Card title="About it">
        <Facts
          facts={[
            ["Name for programs", <code key="name">{agent.name}</code>],
            ["Who answers for it", agent.owner ?? "nobody"],
            ["Its role", roles.find((role) => role.id === inside.role_id)?.name ?? "none"],
          ]}
        />
      </Card>
      {agent.runs_elsewhere ? (
        <Elsewhere team={team_id} agent={agent} />
      ) : (
        <>
          <Versions path={path} inside={inside} mayEdit={mayEdit} mayPublish={rights.has("releases.publish")} />
          <Timetable path={path} schedules={inside.schedules} isLive={agent.is_live} mayEdit={mayEdit} />
          <Runs path={path} runs={runs} />
          <CodeCard
            title="Ask it from a program"
            about="With a key of this team that is made for agents, in TOMATO_API_KEY. The answer comes later, so the program asks for it again."
            choiceOf="Language"
            versions={writeAgentCode(settings.publicGateway, agent.name)}
          />
        </>
      )}
    </>
  );
}

function Elsewhere({ team, agent }: { team: string; agent: Agent }) {
  return (
    <Card
      title="It runs elsewhere"
      about="It is a program of yours that comes to our gateway with a key of its own."
      actions={<ButtonLink href={`/teams/${team}/keys`}>Applications and API keys</ButtonLink>}
    >
      <ul className="grid list-disc gap-1.5 pl-5">
        <li>
          Its key: on the page “Applications and API keys”, for the application <code>{agent.name}</code>.
        </li>
        <li>What it may use: the same as every application, or only what you choose there.</li>
        <li>“Switch off” above stops all its keys within a second, wherever it runs.</li>
        <li>What it asks is in the traces of this team, under its name.</li>
      </ul>
    </Card>
  );
}

type OnOffParts = {
  path: { team_id: string; agent_id: string };
  agent: Agent;
  owner_id: string | null;
  role_id: string;
};

function OnOff({ path, agent, owner_id, role_id }: OnOffParts) {
  const { title, description, is_disabled } = agent;
  const other = { title, description, owner_id, role_id, is_disabled: !is_disabled };
  return (
    <FormDialog
      open={is_disabled ? "Switch on" : "Switch off"}
      look={is_disabled ? "plain" : "danger"}
      title={`Switch ${title} ${is_disabled ? "on" : "off"}?`}
      about={
        is_disabled
          ? "Within a second it works again, also by its timetable."
          : "Within a second it can ask no model and use no tool any more. What it is doing now stops too."
      }
      change={saveAgent.bind(null, path, other)}
      submit={is_disabled ? "Switch on" : "Switch off"}
      isDanger={!is_disabled}
    />
  );
}
