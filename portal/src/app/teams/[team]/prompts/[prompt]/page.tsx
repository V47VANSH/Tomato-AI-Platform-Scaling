import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { changePrompt, removePrompt } from "@/app/teams/[team]/prompts/actions";
import { ReleaseRule } from "@/app/teams/[team]/prompts/[prompt]/release-rule";
import { Try } from "@/app/teams/[team]/prompts/[prompt]/try";
import { VersionText } from "@/app/teams/[team]/prompts/[prompt]/version-text";
import { Versions } from "@/app/teams/[team]/prompts/[prompt]/versions";
import { Badge } from "@/components/badge";
import { ButtonLink } from "@/components/button";
import { CodeCard } from "@/components/code-card";
import { FormDialog } from "@/components/dialog";
import { Field } from "@/components/field";
import { Notice } from "@/components/notice";
import { PageHead } from "@/components/page-head";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, Rights } from "@/control-plane/frame";
import type { Prompt } from "@/control-plane/schema";
import { settings } from "@/settings";
import type { Search } from "@/words/address";
import { PRODUCTION, writePromptCode } from "@/words/prompts";

export const metadata: Metadata = { title: "Prompt" };

export type PromptAddress = { params: Promise<{ team: string; prompt: string }> };

/** One prompt of this team: its versions, the text of one of them, and a place to try it. */
export default async function PromptPage({ params, searchParams }: PromptAddress & { searchParams: Promise<Search> }) {
  const { team: team_id, prompt: prompt_id } = await params;
  const { version: wanted } = await searchParams;
  const path = { team_id, prompt_id };
  const inTeam = { params: { path: { team_id } } };
  const api = await controlPlane();
  const [{ permissions }, prompts, inside, requests, models, routes] = await Promise.all([
    readFrame(team_id),
    look(api.GET("/api/teams/{team_id}/prompts", inTeam)),
    look(api.GET("/api/teams/{team_id}/prompts/{prompt_id}", { params: { path } })),
    look(api.GET("/api/teams/{team_id}/change-requests", inTeam)),
    look(api.GET("/api/teams/{team_id}/models", inTeam)),
    look(api.GET("/api/teams/{team_id}/routes", inTeam)),
  ]);
  const prompt = prompts.find((one) => one.id === prompt_id);
  if (!prompt) notFound();
  const rights = new Rights(permissions);
  const liveId = inside.labels.find(({ label }) => label === PRODUCTION)?.version_id;
  const live = inside.versions.find((version) => version.id === liveId);
  const shown = inside.versions.find((version) => version.id === wanted) ?? live ?? inside.versions[0];
  const waiting = requests.find(
    ({ status, proposal }) => status === "waiting" && proposal.kind === "release" && proposal.prompt_id === prompt_id,
  );
  const names = [...routes, ...models].filter((one) => one.kind === "chat" && one.is_mine).map((one) => one.name);
  return (
    <>
      <PageHead
        title={prompt.name}
        about={
          <>
            {prompt.description || "A prompt of this team"}{" "}
            {live ? (
              <Badge tone="good">version {live.number} in production</Badge>
            ) : (
              <Badge tone="neutral">not in production yet</Badge>
            )}
          </>
        }
        actions={<Actions prompt={prompt} path={path} mayEdit={rights.has("prompts.edit")} />}
      />
      {waiting?.proposal.kind === "release" && (
        <Notice>
          Version {waiting.proposal.number} waits for somebody who allows it to go into production.{" "}
          <Link href={`/teams/${team_id}/change-requests`} prefetch={false} className="underline underline-offset-4">
            Look at the request
          </Link>
        </Notice>
      )}
      <Versions
        path={path}
        inside={inside}
        shown={shown?.id}
        live={live}
        mayEdit={rights.has("prompts.edit")}
        mayRelease={rights.has("releases.publish")}
      />
      {shown && <VersionText version={shown} live={live} />}
      {shown && rights.has("development_keys.create") && (
        <Try key={shown.id} team={team_id} prompt={prompt.name} version={shown} models={names} />
      )}
      {shown && (
        <CodeCard
          title="Use it in a program"
          about="With a key of this team in TOMATO_API_KEY. The program names no version, so it gets the one in production, from the next second on."
          choiceOf="Language"
          versions={writePromptCode(
            settings.publicGateway,
            prompt.name,
            (live ?? shown).variables.map((variable) => variable.name),
          )}
        />
      )}
      <ReleaseRule team={team_id} needsApproval={inside.release_needs_approval} mayEdit={rights.has("access.manage")} />
    </>
  );
}

type ActionParts = { prompt: Prompt; path: { team_id: string; prompt_id: string }; mayEdit: boolean };

function Actions({ prompt, path, mayEdit }: ActionParts) {
  return (
    <>
      <ButtonLink href={`/teams/${path.team_id}/things/${path.prompt_id}`}>Who may use it</ButtonLink>
      {mayEdit && (
        <>
          <FormDialog
            open="Change"
            title={`Change ${prompt.name}`}
            about="Its texts are changed with a new version."
            change={changePrompt.bind(null, path)}
            submit="Save"
          >
            <Field label="What it is for" name="description" maxLength={500} defaultValue={prompt.description} />
          </FormDialog>
          <FormDialog
            open="Remove"
            look="danger"
            title={`Remove ${prompt.name}?`}
            about="All its versions go too, and programs that still use it are refused. This cannot be undone."
            change={removePrompt.bind(null, path)}
            submit="Remove"
            isDanger
          />
          <ButtonLink look="main" href={`/teams/${path.team_id}/prompts/${path.prompt_id}/write`}>
            New version
          </ButtonLink>
        </>
      )}
    </>
  );
}
