import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { addDocument, changeBase, removeBase, saveBase } from "@/app/teams/[team]/knowledge/actions";
import { Documents } from "@/app/teams/[team]/knowledge/[base]/documents";
import { Asked, Questions } from "@/app/teams/[team]/knowledge/[base]/questions";
import { SearchHere } from "@/app/teams/[team]/knowledge/[base]/search-here";
import { AboutFields, ChoiceOfDocuments, FileFields, ResponsibleField } from "@/app/teams/[team]/knowledge/fields";
import { Badge } from "@/components/badge";
import { ButtonLink } from "@/components/button";
import { Card } from "@/components/card";
import { CodeCard } from "@/components/code-card";
import { CopyButton } from "@/components/copy-button";
import { FormDialog } from "@/components/dialog";
import { Facts } from "@/components/facts";
import { Field } from "@/components/field";
import { Notice } from "@/components/notice";
import { PageHead } from "@/components/page-head";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, Rights } from "@/control-plane/frame";
import type { KnowledgeBase, KnowledgeInside } from "@/control-plane/schema";
import { settings } from "@/settings";
import { stateOfBase } from "@/words/knowledge";
import { DATA_LEVELS } from "@/words/providers";
import { adviceFor, writeSetup } from "@/words/tool-setup";

export const metadata: Metadata = { title: "Knowledge base" };

type Address = { params: Promise<{ team: string; base: string }> };

/** One knowledge base. Of those of other teams one sees what they are for, and can search in them. */
export default async function KnowledgeBasePage({ params }: Address) {
  const { team: id, base: base_id } = await params;
  const api = await controlPlane();
  const [{ role, permissions }, bases] = await Promise.all([
    readFrame(id),
    look(api.GET("/api/teams/{team_id}/knowledge", { params: { path: { team_id: id } } })),
  ]);
  const base = bases.find((one) => one.id === base_id);
  if (!base) notFound();
  const path = { team_id: id, base_id };
  const isOpen = base.is_ours && role !== null; // the Platform team sees that it is there, and not what is in it
  const inside = isOpen ? await look(api.GET("/api/teams/{team_id}/knowledge/{base_id}", { params: { path } })) : null;
  const mayEdit = isOpen && new Rights(permissions).has("knowledge.edit");
  const address = `${settings.publicGateway}/mcp/${base.name}`;
  const { word, tone } = stateOfBase(base);
  return (
    <>
      <PageHead
        title={base.name}
        about={
          <>
            {base.is_combined ? "Combined knowledge base" : "Knowledge base"} of the team {base.team}{" "}
            <Badge tone={tone}>{word}</Badge>
          </>
        }
        actions={
          <>
            {base.is_ours && <ButtonLink href={`/teams/${id}/things/${base.id}`}>Who may use it</ButtonLink>}
            {mayEdit && inside && <BaseActions base={base} inside={inside} team={id} />}
          </>
        }
      />
      {!base.has_team && (
        <Notice>
          Your team has not got it yet. You can ask for it on the page{" "}
          <Link href={`/teams/${id}/access`} prefetch={false} className="underline underline-offset-4">
            My access
          </Link>
          .
        </Notice>
      )}
      <Card title="About it">
        <Facts
          facts={[
            [
              "Address for programs",
              <span key="address" className="flex flex-wrap items-center gap-2">
                <code className="break-all">{address}</code>
                <CopyButton text={address} />
              </span>,
            ],
            ["What is written in it", base.description],
            ["How sensitive it is", DATA_LEVELS[base.data_level].about],
          ]}
        />
      </Card>
      {base.is_mine && base.enabled && <SearchHere team={id} base={base.name} />}
      {inside && (
        <>
          <Documents base={base} documents={inside.documents} team={id} />
          <Questions path={path} inside={inside} mayEdit={mayEdit} />
          <Asked asked={inside.asked} documents={inside.documents} />
        </>
      )}
      <CodeCard
        title="Use it in a program"
        about={`It is a tool server with the one tool “search”. With a key of this team that is made for tools, in TOMATO_API_KEY.${adviceFor(base.data_level)}`}
        choiceOf="Program"
        versions={writeSetup(base.name, address)}
      />
    </>
  );
}

async function BaseActions({ base, inside, team }: { base: KnowledgeBase; inside: KnowledgeInside; team: string }) {
  const path = { team_id: team, base_id: base.id };
  const teamPath = { params: { path: { team_id: team } } };
  const api = await controlPlane();
  const [members, choosable] = await Promise.all([
    look(api.GET("/api/teams/{team_id}/members", teamPath)),
    base.is_combined ? look(api.GET("/api/teams/{team_id}/knowledge-documents", teamPath)) : [],
  ]);
  const chosen = base.is_combined ? inside.documents.map((document) => document.id) : null;
  const other = {
    description: base.description,
    data_level: base.data_level,
    enabled: !base.enabled,
    documents: chosen,
  };
  return (
    <>
      <FormDialog
        open="Change"
        title={`Change ${base.name}`}
        change={changeBase.bind(null, path, { isCombined: base.is_combined, enabled: base.enabled })}
        submit="Save"
      >
        <AboutFields base={base} />
        {chosen && <ChoiceOfDocuments documents={choosable} chosen={chosen} />}
      </FormDialog>
      <FormDialog
        open={base.enabled ? "Switch off" : "Switch on"}
        look={base.enabled ? "danger" : "plain"}
        title={`Switch ${base.name} ${base.enabled ? "off" : "on"}?`}
        about={
          base.enabled
            ? "Within a second nobody can search in it, also not through a combined one."
            : "Within a second it can be searched again."
        }
        change={saveBase.bind(null, path, other)}
        submit={base.enabled ? "Switch off" : "Switch on"}
        isDanger={base.enabled}
      />
      <FormDialog
        open="Remove"
        look="danger"
        title={`Remove ${base.name}?`}
        about={
          base.is_combined
            ? "The documents stay in their own bases. This cannot be undone."
            : "With all its documents, and with everybody's access to them. This cannot be undone."
        }
        change={removeBase.bind(null, path)}
        submit="Remove"
        isDanger
      />
      {!base.is_combined && (
        <FormDialog
          open="Add a document"
          look="main"
          title="Add a document"
          about="We read it at once. It counts when somebody else of your team has approved it."
          change={addDocument.bind(null, path)}
          submit="Add"
        >
          <Field label="Name" name="name" maxLength={200} placeholder="Rules for business trips" required />
          <FileFields />
          <ResponsibleField members={members} />
        </FormDialog>
      )}
    </>
  );
}
