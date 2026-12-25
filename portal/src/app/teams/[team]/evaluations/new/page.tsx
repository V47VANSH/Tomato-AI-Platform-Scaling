import type { Metadata } from "next";

import { startEvaluation } from "@/app/teams/[team]/evaluations/actions";
import type { TeamPage } from "@/app/teams/[team]/layout";
import { Button, ButtonLink } from "@/components/button";
import { Card } from "@/components/card";
import { CheckBox, Choice } from "@/components/field";
import { Form } from "@/components/form";
import { NothingHere } from "@/components/nothing-here";
import { PageHead } from "@/components/page-head";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import type { DatasetInside, PromptInside } from "@/control-plane/schema";
import type { Search } from "@/words/address";
import { ago } from "@/words/times";

export const metadata: Metadata = { title: "New comparison" };

const SERVED_VERSIONS = 20; // older ones without a label are not known to the gateways

/** First a data set and a prompt, then which of its versions and which models. */
export default async function NewEvaluationPage({
  params,
  searchParams,
}: TeamPage & { searchParams: Promise<Search> }) {
  const { team: team_id } = await params;
  const wanted = await searchParams;
  const inTeam = { params: { path: { team_id } } };
  const api = await controlPlane();
  const [datasets, all, models, routes] = await Promise.all([
    look(api.GET("/api/teams/{team_id}/datasets", inTeam)),
    look(api.GET("/api/teams/{team_id}/prompts", inTeam)),
    look(api.GET("/api/teams/{team_id}/models", inTeam)),
    look(api.GET("/api/teams/{team_id}/routes", inTeam)),
  ]);
  const prompts = all.filter((prompt) => prompt.is_ours && prompt.versions > 0);
  const dataset = datasets.find((one) => one.id === wanted.dataset);
  const prompt = prompts.find((one) => one.id === wanted.prompt);
  const names = [...models, ...routes].filter((one) => one.kind === "chat" && one.is_mine).map((one) => one.name);
  return (
    <>
      <PageHead
        title="New comparison"
        about="Every question goes to every version with every model. The requests count as yours, and this team pays for them. They wait while others ask, and use at most 80% of a limit."
      />
      {prompts.length === 0 || datasets.length === 0 ? (
        <Card isFlush>
          <NothingHere title="Something is missing">
            <p className="mb-4">A comparison needs a prompt of this team and a data set.</p>
            <ButtonLink href={`/teams/${team_id}/${prompts.length === 0 ? "prompts" : "evaluations"}`}>
              Make one
            </ButtonLink>
          </NothingHere>
        </Card>
      ) : (
        <Card title="What to compare">
          <form method="get" className="flex flex-wrap items-end gap-4">
            <Choice label="Data set" name="dataset" defaultValue={dataset?.id}>
              {datasets.map(({ id, name, items }) => (
                <option key={id} value={id}>
                  {name} ({items})
                </option>
              ))}
            </Choice>
            <Choice label="Prompt" name="prompt" defaultValue={prompt?.id}>
              {prompts.map(({ id, name }) => (
                <option key={id} value={id}>
                  {name}
                </option>
              ))}
            </Choice>
            <Button type="submit">Show versions</Button>
          </form>
        </Card>
      )}
      {dataset && prompt && (
        <Start
          key={dataset.id + prompt.id}
          path={{ team_id, dataset_id: dataset.id }}
          models={names}
          {...await readBoth(team_id, dataset.id, prompt.id)}
        />
      )}
    </>
  );
}

async function readBoth(team_id: string, dataset_id: string, prompt_id: string) {
  const api = await controlPlane();
  const [dataset, prompt] = await Promise.all([
    look(api.GET("/api/teams/{team_id}/datasets/{dataset_id}", { params: { path: { team_id, dataset_id } } })),
    look(api.GET("/api/teams/{team_id}/prompts/{prompt_id}", { params: { path: { team_id, prompt_id } } })),
  ]);
  return { dataset, prompt };
}

type StartParts = {
  path: { team_id: string; dataset_id: string };
  dataset: DatasetInside;
  prompt: PromptInside;
  models: string[];
};

function Start({ path, dataset, prompt, models }: StartParts) {
  const needsJudge = dataset.items.some((item) => item.scorer === "judge");
  return (
    <Card title="Versions and models">
      <Form change={startEvaluation.bind(null, path)} submit="Start">
        <div className="grid gap-6 sm:grid-cols-2">
          <fieldset className="grid content-start gap-2">
            <legend className="mb-2 font-medium">Versions, up to 4</legend>
            {prompt.versions.slice(0, SERVED_VERSIONS).map((version, place) => (
              <CheckBox
                key={version.id}
                name="version"
                value={version.id}
                label={`Version ${version.number}`}
                hint={version.note || ago(version.created_at)}
                defaultChecked={place < 2}
              />
            ))}
          </fieldset>
          <fieldset className="grid max-h-80 content-start gap-2 overflow-y-auto">
            <legend className="mb-2 font-medium">Models, up to 4</legend>
            {models.map((name) => (
              <CheckBox key={name} name="model" value={name} label={name} />
            ))}
          </fieldset>
        </div>
        {needsJudge && (
          <Choice
            label="Model that judges"
            name="judge"
            hint="Better a strong one, and none of those that are compared. It learns neither the version nor the model. Its cost is shown apart."
          >
            {models.map((name) => (
              <option key={name}>{name}</option>
            ))}
          </Choice>
        )}
      </Form>
    </Card>
  );
}
