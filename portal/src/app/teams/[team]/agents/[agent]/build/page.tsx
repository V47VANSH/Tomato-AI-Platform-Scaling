import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { addVersion } from "@/app/teams/[team]/agents/actions";
import type { AgentAddress } from "@/app/teams/[team]/agents/[agent]/page";
import { ButtonLink } from "@/components/button";
import { Card } from "@/components/card";
import { CheckBox, Choice, Field, TextArea } from "@/components/field";
import { Form } from "@/components/form";
import { NoRight } from "@/components/no-right";
import { PageHead } from "@/components/page-head";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, Rights } from "@/control-plane/frame";
import type { AgentThing, AgentVersion } from "@/control-plane/schema";
import type { Search } from "@/words/address";
import { USABLE } from "@/words/agents";

export const metadata: Metadata = { title: "Build an agent" };

const EXAMPLE = `You tell the team what has changed since yesterday.

1. Search in the knowledge base for new rules.
2. Write three short sentences, the most important first.
3. If there is nothing new, say so. Never guess.`;

/** A new version. It begins with what was in the last one, or in the one that somebody has chosen. */
export default async function BuildPage({ params, searchParams }: AgentAddress & { searchParams: Promise<Search> }) {
  const { team: team_id, agent: agent_id } = await params;
  const { from } = await searchParams;
  const path = { team_id, agent_id };
  const { permissions } = await readFrame(team_id);
  if (!new Rights(permissions).has("agents.edit")) return <NoRight needed="Build agents and skills" />;
  const api = await controlPlane();
  const [agents, inside, models, routes] = await Promise.all([
    look(api.GET("/api/teams/{team_id}/agents", { params: { path: { team_id } } })),
    look(api.GET("/api/teams/{team_id}/agents/{agent_id}", { params: { path } })),
    look(api.GET("/api/teams/{team_id}/models", { params: { path: { team_id } } })),
    look(api.GET("/api/teams/{team_id}/routes", { params: { path: { team_id } } })),
  ]);
  const agent = agents.find((one) => one.id === agent_id);
  if (!agent || agent.runs_elsewhere) notFound();
  const before = inside.versions.find((version) => version.id === from) ?? inside.versions[0];
  const forChats = [...routes, ...models].filter((one) => one.kind === "chat" && one.is_mine).map((one) => one.name);
  return (
    <>
      <PageHead
        title={`Build ${agent.title}`}
        about={
          before
            ? `You see version ${before.number}. Saving makes a new one, and the live one stays as it is.`
            : "The first version. Nobody else can use it before somebody makes it live."
        }
        actions={<ButtonLink href={`/teams/${team_id}/agents/${agent_id}`}>Back to the agent</ButtonLink>}
      />
      <Form change={addVersion.bind(null, path)} submit="Save and try">
        <Card title="What it does">
          <div className="grid gap-4">
            <TextArea
              label="Instructions"
              name="instructions"
              rows={12}
              maxLength={50_000}
              defaultValue={before?.instructions}
              placeholder={EXAMPLE}
              hint="Write them as for a new colleague: the task, the order, and when to stop."
              required
            />
            <ModelChoice names={["auto", ...forChats]} chosen={before?.model} />
          </div>
        </Card>
        <Card
          title="What it can use"
          about="Only what is ticked. For a person it does no more than this person may do too, and what needs an approval waits for it."
        >
          <Usable choices={inside.choices} before={before} mayServe={inside.may_serve_customers} />
        </Card>
        <Card title="When it has to stop" about="So a mistake stays cheap. The limits of your team count too.">
          <div className="grid gap-4 sm:grid-cols-3">
            <Field
              label="Questions to the model"
              name="most_steps"
              type="number"
              min={1}
              max={100}
              defaultValue={before?.most_steps ?? 20}
              required
            />
            <Field
              label="Seconds of work"
              name="most_seconds"
              type="number"
              min={5}
              max={3600}
              defaultValue={before?.most_seconds ?? 300}
              hint="Waiting for a person does not count."
              required
            />
            <Field
              label="Tokens"
              name="most_tokens"
              type="number"
              min={1000}
              max={10_000_000}
              defaultValue={before?.most_tokens ?? 200_000}
              required
            />
          </div>
        </Card>
        <Card title="For your team">
          <Field
            label="What is new in this version"
            name="note"
            maxLength={500}
            placeholder="Says where a rule is from"
          />
        </Card>
      </Form>
    </>
  );
}

function ModelChoice({ names, chosen }: { names: string[]; chosen?: string }) {
  const all = [...new Set(chosen ? [...names, chosen] : names)];
  return (
    <Choice
      label="Model or virtual model"
      name="model"
      defaultValue={chosen ?? "auto"}
      hint="It has to be one that can use tools. A virtual model chooses for you, and has a second one if the first does not answer."
    >
      {all.map((name) => (
        <option key={name} value={name}>
          {name}
        </option>
      ))}
    </Choice>
  );
}

type UsableParts = { choices: AgentThing[]; before?: AgentVersion; mayServe: boolean };

function Usable({ choices, before, mayServe }: UsableParts) {
  return (
    <div className="grid gap-6">
      {USABLE.map(({ kind, title }) => {
        const things = choices.filter((thing) => thing.kind === kind);
        return (
          <fieldset key={kind} className="grid gap-2">
            <legend className="mb-1.5 font-medium">{title}</legend>
            {things.length === 0 && <p className="text-muted">There is nothing that this agent may use.</p>}
            <div className="grid max-h-80 gap-2.5 overflow-y-auto sm:grid-cols-2">
              {things.map((thing) => (
                <CheckBox
                  key={thing.id}
                  label={thing.name}
                  name="things"
                  value={thing.id}
                  defaultChecked={before?.things.includes(thing.id)}
                />
              ))}
            </div>
          </fieldset>
        );
      })}
      <CheckBox
        label="It can take notes about the person who asks"
        name="remembers"
        defaultChecked={before?.remembers}
        hint="For the next conversation with the same person. Without personal data, and each person can see and remove them."
      />
      {mayServe && (
        <CheckBox
          label="It serves customers of Tomato"
          name="serves_customers"
          defaultChecked={before?.serves_customers}
          hint="In the support chat it can read the orders of the customer it talks to, and ask for refunds. Our rules decide about each one, and large ones wait for a person."
        />
      )}
    </div>
  );
}
