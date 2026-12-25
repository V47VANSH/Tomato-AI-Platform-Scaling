import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { addVersion, removeDocument, saveDocument, setResponsible } from "@/app/teams/[team]/knowledge/actions";
import { Version } from "@/app/teams/[team]/knowledge/[base]/[document]/version";
import { FileFields, ResponsibleField } from "@/app/teams/[team]/knowledge/fields";
import { Badge } from "@/components/badge";
import { ButtonLink } from "@/components/button";
import { FormDialog } from "@/components/dialog";
import { LookAgain } from "@/components/look-again";
import { PageHead } from "@/components/page-head";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, Rights } from "@/control-plane/frame";
import type { KnowledgeDocument, Member } from "@/control-plane/schema";
import { isBeingRead, stateOfDocument } from "@/words/knowledge";

export const metadata: Metadata = { title: "Document" };

type Address = {
  params: Promise<{ team: string; base: string; document: string }>;
  searchParams: Promise<{ version?: string }>;
};

/** One document and all its versions. Of one version the text is open: the one in the address, or the newest. */
export default async function DocumentPage({ params, searchParams }: Address) {
  const { team, base, document: document_id } = await params;
  const { version: wanted } = await searchParams;
  const path = { team_id: team, base_id: base, document_id };
  const api = await controlPlane();
  const [{ permissions }, inside, versions, members] = await Promise.all([
    readFrame(team),
    look(api.GET("/api/teams/{team_id}/knowledge/{base_id}", { params: { path } })),
    look(api.GET("/api/teams/{team_id}/knowledge/{base_id}/documents/{document_id}/versions", { params: { path } })),
    look(api.GET("/api/teams/{team_id}/members", { params: { path: { team_id: team } } })),
  ]);
  const document = inside.documents.find((one) => one.id === document_id);
  const open = versions.find((version) => version.id === wanted) ?? versions[0];
  if (!document || !open) notFound();
  const address = "/api/teams/{team_id}/knowledge/{base_id}/documents/{document_id}/versions/{version_id}";
  const text = await look(api.GET(address, { params: { path: { ...path, version_id: open.id } } }));
  const mayEdit = new Rights(permissions).has("knowledge.edit");
  const { word, tone } = stateOfDocument(document);
  return (
    <>
      {versions.some(isBeingRead) && <LookAgain />}
      <PageHead
        title={document.name}
        about={
          <>
            In {document.base},{" "}
            {document.responsible ? `${document.responsible} is responsible` : "nobody is responsible"}{" "}
            <Badge tone={tone}>{word}</Badge>
          </>
        }
        actions={
          <>
            <ButtonLink href={`/teams/${team}/knowledge/${base}`}>All documents</ButtonLink>
            {mayEdit && <DocumentActions document={document} path={path} members={members} />}
          </>
        }
      />
      {versions.map((version) => (
        <Version
          key={version.id}
          version={version}
          path={path}
          text={version.id === open.id ? text : undefined}
          mayEdit={mayEdit}
        />
      ))}
    </>
  );
}

type Parts = {
  document: KnowledgeDocument;
  path: { team_id: string; base_id: string; document_id: string };
  members: Member[];
};

function DocumentActions({ document, path, members }: Parts) {
  const { enabled, responsible_id } = document;
  return (
    <>
      <FormDialog
        open="Responsible"
        title={`Who is responsible for ${document.name}?`}
        change={setResponsible.bind(null, path, enabled)}
        submit="Save"
      >
        <ResponsibleField members={members} chosen={responsible_id} />
      </FormDialog>
      <FormDialog
        open={enabled ? "Switch off" : "Switch on"}
        look={enabled ? "danger" : "plain"}
        title={`Switch ${document.name} ${enabled ? "off" : "on"}?`}
        about={enabled ? "From the next search on nobody finds it." : "From the next search on it is found again."}
        change={saveDocument.bind(null, path, { enabled: !enabled, responsible_id })}
        submit={enabled ? "Switch off" : "Switch on"}
        isDanger={enabled}
      />
      <FormDialog
        open="Remove"
        look="danger"
        title={`Remove ${document.name}?`}
        about="With all its versions. This cannot be undone."
        change={removeDocument.bind(null, path)}
        submit="Remove"
        isDanger
      />
      <FormDialog
        open="New version"
        look="main"
        title={`A new version of ${document.name}`}
        about="The old one counts until somebody else of your team has approved the new one."
        change={addVersion.bind(null, path)}
        submit="Add"
      >
        <FileFields />
      </FormDialog>
    </>
  );
}
