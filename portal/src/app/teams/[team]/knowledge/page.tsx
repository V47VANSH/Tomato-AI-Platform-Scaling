import type { Metadata } from "next";
import Link from "next/link";

import type { TeamPage } from "@/app/teams/[team]/layout";
import { addBase } from "@/app/teams/[team]/knowledge/actions";
import { AboutFields, ChoiceOfDocuments, NameField } from "@/app/teams/[team]/knowledge/fields";
import { Badge } from "@/components/badge";
import { Card } from "@/components/card";
import { FormDialog } from "@/components/dialog";
import { NothingHere } from "@/components/nothing-here";
import { PageHead } from "@/components/page-head";
import { Cell, Row, Table } from "@/components/table";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, Rights } from "@/control-plane/frame";
import type { KnowledgeBase } from "@/control-plane/schema";
import { stateOfBase } from "@/words/knowledge";

export const metadata: Metadata = { title: "Knowledge" };

export default async function KnowledgePage({ params }: TeamPage) {
  const { team: id } = await params;
  const path = { params: { path: { team_id: id } } };
  const api = await controlPlane();
  const [{ team, permissions }, bases] = await Promise.all([
    readFrame(id),
    look(api.GET("/api/teams/{team_id}/knowledge", path)),
  ]);
  const mayEdit = new Rights(permissions).has("knowledge.edit");
  const choosable = mayEdit ? await look(api.GET("/api/teams/{team_id}/knowledge-documents", path)) : [];
  const ours = bases.filter((base) => base.is_ours);
  const others = bases.filter((base) => !base.is_ours);
  const inFront = team.is_platform ? "" : `${team.slug}-`;
  return (
    <>
      <PageHead
        title="Knowledge"
        about="Documents of the company that agents, programs and people can search. An answer names the document that it comes from."
        actions={
          mayEdit && (
            <>
              <FormDialog
                open="Combine documents"
                title="New combined knowledge base"
                about="A choice of documents from all bases that your team has. When one of them changes, it changes here too."
                change={addBase.bind(null, id, true)}
                submit="Add"
              >
                <NameField inFront={inFront} />
                <AboutFields />
                <ChoiceOfDocuments documents={choosable} />
              </FormDialog>
              <FormDialog
                open="New knowledge base"
                look="main"
                title="New knowledge base"
                about="A place for documents that belong together. Then you add the files."
                change={addBase.bind(null, id, false)}
                submit="Add"
              >
                <NameField inFront={inFront} />
                <AboutFields />
              </FormDialog>
            </>
          )
        }
      />
      <Card title={`Knowledge of ${team.name}`} isFlush>
        {ours.length === 0 ? (
          <NothingHere title="This team has no knowledge base of its own">
            Rules, manuals and answers that people look for again and again are a good beginning.
          </NothingHere>
        ) : (
          <Bases label={`Knowledge of ${team.name}`} bases={ours} team={id} />
        )}
      </Card>
      {others.length > 0 && (
        <Card title="From other teams" about="Your team has it, or can ask for it." isFlush>
          <Bases label="From other teams" bases={others} team={id} hasOwners />
        </Card>
      )}
    </>
  );
}

type Parts = { label: string; bases: KnowledgeBase[]; team: string; hasOwners?: boolean };

function Bases({ label, bases, team, hasOwners = false }: Parts) {
  const columns = ["Name", ...(hasOwners ? ["Team"] : []), "What is written in it", "State", "For you"];
  return (
    <Table label={label} columns={[...columns, { name: "Documents", isNumber: true }]}>
      {bases.map((base) => (
        <Row key={base.id}>
          <Cell>
            <Link
              href={`/teams/${team}/knowledge/${base.id}`}
              prefetch={false}
              className="font-mono font-medium underline-offset-4 hover:underline"
            >
              {base.name}
            </Link>
            {base.is_combined && <span className="text-muted block text-xs">combined</span>}
          </Cell>
          {hasOwners && <Cell>{base.team}</Cell>}
          <Cell isWide>{base.description}</Cell>
          <Cell>
            <Badge tone={stateOfBase(base).tone}>{stateOfBase(base).word}</Badge>{" "}
            {base.waiting > 0 && <Badge tone="info">{base.waiting} to approve</Badge>}
          </Cell>
          <Cell>{base.is_mine ? "yes" : base.has_team ? "not for you" : "ask for it"}</Cell>
          <Cell isNumber>{base.documents}</Cell>
        </Row>
      ))}
    </Table>
  );
}
