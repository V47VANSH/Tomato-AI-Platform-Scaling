import type { Metadata } from "next";
import Link from "next/link";

import type { TeamPage } from "@/app/teams/[team]/layout";
import { addPrompt } from "@/app/teams/[team]/prompts/actions";
import { Badge } from "@/components/badge";
import { ButtonLink } from "@/components/button";
import { Card } from "@/components/card";
import { FormDialog } from "@/components/dialog";
import { Field } from "@/components/field";
import { NothingHere } from "@/components/nothing-here";
import { PageHead } from "@/components/page-head";
import { Cell, Row, Table } from "@/components/table";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, Rights } from "@/control-plane/frame";
import type { Prompt } from "@/control-plane/schema";
import { count } from "@/words/numbers";
import { ago } from "@/words/times";

export const metadata: Metadata = { title: "Prompts" };

export default async function PromptsPage({ params }: TeamPage) {
  const { team: id } = await params;
  const api = await controlPlane();
  const [{ team, permissions }, prompts] = await Promise.all([
    readFrame(id),
    look(api.GET("/api/teams/{team_id}/prompts", { params: { path: { team_id: id } } })),
  ]);
  const mayEdit = new Rights(permissions).has("prompts.edit");
  const inFront = team.is_platform ? "" : " The name of your team is put in front.";
  return (
    <>
      <PageHead
        title="Prompts"
        about="What models are told, written here instead of in a program. Programs use a prompt by its name, so a better text reaches them without a change of the program."
        actions={
          mayEdit && (
            <FormDialog
              open="New prompt"
              look="main"
              title="New prompt"
              change={addPrompt.bind(null, id)}
              submit="Go on"
            >
              <Field
                label="Name"
                name="name"
                placeholder="refund-reply"
                pattern="[a-z0-9]+(-[a-z0-9]+)*"
                title="Small letters, digits and single dashes, like refund-reply"
                maxLength={60}
                hint={`Programs use it, so it stays as it is.${inFront}`}
                required
              />
              <Field label="What it is for" name="description" maxLength={500} placeholder="Answers about a refund" />
            </FormDialog>
          )
        }
      />
      <Card title="All prompts" isFlush>
        {prompts.length === 0 ? (
          <NothingHere title="No prompt yet">
            Write down what you tell a model today inside your program. Then everybody can improve it, and go back.
          </NothingHere>
        ) : (
          <Table
            label="All prompts"
            columns={[
              "Name",
              "Team",
              "In production",
              { name: "Versions", isNumber: true },
              { name: "Actions", isHidden: true },
            ]}
          >
            {prompts.map((prompt) => (
              <Line key={prompt.id} team={id} prompt={prompt} />
            ))}
          </Table>
        )}
      </Card>
    </>
  );
}

function Line({ team, prompt }: { team: string; prompt: Prompt }) {
  const { id, name, description, is_ours, has_team, live_number, live_since } = prompt;
  return (
    <Row>
      <Cell isWide>
        {is_ours ? (
          <Link
            href={`/teams/${team}/prompts/${id}`}
            prefetch={false}
            className="font-medium underline underline-offset-4"
          >
            <code>{name}</code>
          </Link>
        ) : (
          <code className="font-medium">{name}</code>
        )}
        <span className="text-muted block text-xs">{description}</span>
      </Cell>
      <Cell>
        {prompt.team} {!has_team && <Badge tone="neutral">ask for access</Badge>}
      </Cell>
      <Cell>
        {live_number === null ? (
          <span className="text-muted">nothing yet</span>
        ) : (
          <>
            version {live_number}
            {live_since && <span className="text-muted block text-xs">{ago(live_since)}</span>}
          </>
        )}
      </Cell>
      <Cell isNumber>{is_ours ? count(prompt.versions) : "–"}</Cell>
      <Cell>
        <div className="flex justify-end">
          <ButtonLink isSmall href={`/teams/${team}/things/${id}`} aria-label={`Who may use it: ${name}`}>
            Who may use it
          </ButtonLink>
        </div>
      </Cell>
    </Row>
  );
}
