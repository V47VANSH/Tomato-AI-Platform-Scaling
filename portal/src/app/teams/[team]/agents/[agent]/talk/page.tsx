import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { ask, forget } from "@/app/teams/[team]/agents/actions";
import type { AgentAddress } from "@/app/teams/[team]/agents/[agent]/page";
import { ButtonLink } from "@/components/button";
import { Card } from "@/components/card";
import { FormDialog } from "@/components/dialog";
import { TextArea } from "@/components/field";
import { Form } from "@/components/form";
import { NothingHere } from "@/components/nothing-here";
import { Notice } from "@/components/notice";
import { PageHead } from "@/components/page-head";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import type { AgentMemory } from "@/control-plane/schema";
import type { Search } from "@/words/address";
import { ago } from "@/words/times";

export const metadata: Metadata = { title: "Ask an agent" };

/** A new conversation, the ones before, and what the agent has noted about this person. */
export default async function TalkPage({ params, searchParams }: AgentAddress & { searchParams: Promise<Search> }) {
  const { team: team_id, agent: agent_id } = await params;
  const { version } = await searchParams;
  const path = { team_id, agent_id };
  const api = await controlPlane();
  const [agents, conversations, memories] = await Promise.all([
    look(api.GET("/api/teams/{team_id}/agents", { params: { path: { team_id } } })),
    look(api.GET("/api/teams/{team_id}/agents/{agent_id}/sessions", { params: { path } })),
    look(api.GET("/api/teams/{team_id}/agents/{agent_id}/memories", { params: { path } })),
  ]);
  const agent = agents.find((one) => one.id === agent_id);
  if (!agent) notFound();
  const chosen = typeof version === "string" ? version : null;
  const here = `/teams/${team_id}/agents/${agent_id}`;
  return (
    <>
      <PageHead
        title={agent.title}
        about={agent.description}
        actions={agent.is_ours && <ButtonLink href={here}>About this agent</ButtonLink>}
      />
      {chosen && (
        <Notice>
          This is a trial of one version. The tools are real: what it does, it does. Make the version live when you like
          it.
        </Notice>
      )}
      <Card title="Ask it">
        <Form change={ask.bind(null, path, chosen)} submit="Ask">
          <TextArea label="Your question" name="question" rows={4} maxLength={20_000} required />
        </Form>
      </Card>
      <Card title="Your conversations" about="Only you can go on with them." isFlush>
        {conversations.length === 0 ? (
          <NothingHere title="None yet" />
        ) : (
          <ul className="divide-line divide-y">
            {conversations.map((one) => (
              <li key={one.id} className="flex items-center justify-between gap-4 px-5 py-3">
                <Link
                  href={`${here}/talk/${one.id}`}
                  prefetch={false}
                  className="min-w-0 truncate underline-offset-4 hover:underline"
                >
                  {one.title}
                </Link>
                <span className="text-muted shrink-0 text-xs">{ago(one.last_at)}</span>
              </li>
            ))}
          </ul>
        )}
      </Card>
      {memories.length > 0 && <Memories path={path} memories={memories} />}
    </>
  );
}

function Memories({ path, memories }: { path: { team_id: string; agent_id: string }; memories: AgentMemory[] }) {
  return (
    <Card
      title="What it remembers about you"
      about="It reads this before each answer to you. Nobody else sees it."
      isFlush
    >
      <ul className="divide-line divide-y">
        {memories.map((one) => (
          <li key={one.id} className="flex items-center justify-between gap-4 px-5 py-3">
            <span className="min-w-0 break-words">{one.text}</span>
            <FormDialog
              open="Forget"
              of={one.text}
              isSmall
              look="danger"
              title="Forget this?"
              about={one.text}
              change={forget.bind(null, { ...path, memory_id: one.id })}
              submit="Forget"
              isDanger
            />
          </li>
        ))}
      </ul>
    </Card>
  );
}
