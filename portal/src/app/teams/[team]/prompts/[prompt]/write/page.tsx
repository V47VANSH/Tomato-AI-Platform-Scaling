import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { addVersion } from "@/app/teams/[team]/prompts/actions";
import type { PromptAddress } from "@/app/teams/[team]/prompts/[prompt]/page";
import { Messages } from "@/app/teams/[team]/prompts/[prompt]/write/messages";
import { ButtonLink } from "@/components/button";
import { Card } from "@/components/card";
import { Choice, Field, TextArea } from "@/components/field";
import { Form } from "@/components/form";
import { NoRight } from "@/components/no-right";
import { PageHead } from "@/components/page-head";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, Rights } from "@/control-plane/frame";
import type { Search } from "@/words/address";

export const metadata: Metadata = { title: "Write a prompt" };

/** A new version. It begins with the text of the newest one, or of the one that somebody has chosen. */
export default async function WritePage({ params, searchParams }: PromptAddress & { searchParams: Promise<Search> }) {
  const { team: team_id, prompt: prompt_id } = await params;
  const { from } = await searchParams;
  const { permissions } = await readFrame(team_id);
  if (!new Rights(permissions).has("prompts.edit")) return <NoRight needed="Write prompts" />;
  const inTeam = { params: { path: { team_id } } };
  const api = await controlPlane();
  const [prompts, inside, models, routes] = await Promise.all([
    look(api.GET("/api/teams/{team_id}/prompts", inTeam)),
    look(api.GET("/api/teams/{team_id}/prompts/{prompt_id}", { params: { path: { team_id, prompt_id } } })),
    look(api.GET("/api/teams/{team_id}/models", inTeam)),
    look(api.GET("/api/teams/{team_id}/routes", inTeam)),
  ]);
  const prompt = prompts.find((one) => one.id === prompt_id);
  if (!prompt) notFound();
  const before = inside.versions.find((version) => version.id === from) ?? inside.versions[0];
  const usable = [...routes, ...models].filter((one) => one.kind === "chat" && one.is_mine).map((one) => one.name);
  const names = [...new Set(before?.model ? [...usable, before.model] : usable)];
  return (
    <>
      <PageHead
        title={`Write ${prompt.name}`}
        about={
          before
            ? `You see version ${before.number}. Saving makes a new one, and no program gets it before a release.`
            : "The first version. No program gets it before a release."
        }
        actions={<ButtonLink href={`/teams/${team_id}/prompts/${prompt_id}`}>Back to the prompt</ButtonLink>}
      />
      <Form change={addVersion.bind(null, { team_id, prompt_id })} submit="Save as a new version">
        <Messages first={before?.messages} usual={before?.variables} />
        <Card
          title="How the model answers"
          about="Only if the program says nothing about it. All of it can stay empty."
        >
          <div className="grid gap-4 sm:grid-cols-3">
            <Choice label="Model or virtual model" name="model" defaultValue={before?.model ?? ""}>
              <option value="">what the program asks for</option>
              {names.map((name) => (
                <option key={name}>{name}</option>
              ))}
            </Choice>
            <Field
              label="Temperature"
              name="temperature"
              type="number"
              min={0}
              max={2}
              step={0.01}
              defaultValue={before?.temperature ?? undefined}
              hint="0: always nearly the same answer."
            />
            <Field
              label="Longest answer, in tokens"
              name="max_tokens"
              type="number"
              min={1}
              max={1_000_000}
              defaultValue={before?.max_tokens ?? undefined}
            />
          </div>
          <div className="mt-4">
            <TextArea
              label="Form of the answer, as a JSON schema"
              name="answer_schema"
              rows={5}
              maxLength={30_000}
              className="font-mono text-xs"
              spellCheck={false}
              defaultValue={before?.answer_schema ? JSON.stringify(before.answer_schema, null, 2) : undefined}
              hint="The gateway checks every answer against it. Empty: free text."
            />
          </div>
        </Card>
        <Card title="For your team">
          <Field label="What is new in this version" name="note" maxLength={500} placeholder="Says sorry only once" />
        </Card>
      </Form>
    </>
  );
}
