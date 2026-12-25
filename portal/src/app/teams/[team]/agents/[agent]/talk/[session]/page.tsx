import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { askAgain, stopRun } from "@/app/teams/[team]/agents/actions";
import { TurnOfTalk } from "@/app/teams/[team]/agents/[agent]/talk/[session]/turn";
import { ButtonLink } from "@/components/button";
import { Card } from "@/components/card";
import { FormDialog } from "@/components/dialog";
import { TextArea } from "@/components/field";
import { Form } from "@/components/form";
import { LookAgain } from "@/components/look-again";
import { PageHead } from "@/components/page-head";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { isGoingOn } from "@/words/agents";

export const metadata: Metadata = { title: "Conversation" };

type Address = { params: Promise<{ team: string; agent: string; session: string }> };

export default async function ConversationPage({ params }: Address) {
  const { team: team_id, agent: agent_id, session: session_id } = await params;
  const path = { team_id, agent_id, session_id };
  const api = await controlPlane();
  const [agents, talk] = await Promise.all([
    look(api.GET("/api/teams/{team_id}/agents", { params: { path: { team_id } } })),
    look(api.GET("/api/teams/{team_id}/agents/{agent_id}/sessions/{session_id}", { params: { path } })),
  ]);
  const agent = agents.find((one) => one.id === agent_id);
  if (!agent) notFound();
  const last = talk.turns.at(-1);
  const isBusy = last !== undefined && isGoingOn(last.status);
  return (
    <>
      {isBusy && <LookAgain />}
      <PageHead
        title={talk.title}
        about={`With ${agent.title}${talk.is_mine ? "" : ". It is the conversation of somebody else, without personal data"}`}
        actions={
          <>
            {agent.is_ours && <ButtonLink href={`/teams/${team_id}/agents/${agent_id}`}>About this agent</ButtonLink>}
            <ButtonLink href={`/teams/${team_id}/agents/${agent_id}/talk`}>All your conversations</ButtonLink>
            {isBusy && last && (
              <FormDialog
                open="Stop"
                look="danger"
                title="Stop it?"
                about="What it has already done stays done."
                change={stopRun.bind(null, { ...path, run_id: last.id })}
                submit="Stop"
                isDanger
              />
            )}
          </>
        }
      />
      <ol className="grid gap-6">
        {talk.turns.map((turn) => (
          <TurnOfTalk key={turn.id} team={team_id} turn={turn} />
        ))}
      </ol>
      {talk.is_mine && !isBusy && (
        <Card title="Go on">
          <Form key={talk.turns.length} change={askAgain.bind(null, path)} submit="Ask">
            <TextArea label="Your next question" name="question" rows={3} maxLength={20_000} required />
          </Form>
        </Card>
      )}
    </>
  );
}
