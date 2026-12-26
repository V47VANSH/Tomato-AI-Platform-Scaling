import type { Metadata } from "next";

import { setGuardrails } from "@/app/teams/[team]/guardrails/actions";
import { WhatTheyFound } from "@/app/teams/[team]/guardrails/findings";
import { Groups } from "@/app/teams/[team]/guardrails/groups";
import { CompanyPolicies, Policies } from "@/app/teams/[team]/guardrails/policies";
import { TryGroup } from "@/app/teams/[team]/guardrails/try-group";
import type { TeamPage } from "@/app/teams/[team]/layout";
import { Card } from "@/components/card";
import { CheckBox, TextArea } from "@/components/field";
import { PageHead } from "@/components/page-head";
import { SavedForm } from "@/components/saved-form";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, readPlatformRights, Rights } from "@/control-plane/frame";
import type { Findings } from "@/control-plane/schema";

export const metadata: Metadata = { title: "Guardrails" };

const PII_MODES = [
  {
    mode: "redact",
    name: "Hide it",
    about: "The model sees a sign in its place, like [PHONE_1], and the answer gets the real value back.",
  },
  { mode: "block", name: "Refuse the request", about: "Nothing is sent to any provider, and the caller is told why." },
];

export default async function GuardrailsPage({ params }: TeamPage) {
  const { team: id } = await params;
  const path = { params: { path: { team_id: id } } };
  const api = await controlPlane();
  const [{ team, permissions }, platform, guardrails, groups, policies, members, models] = await Promise.all([
    readFrame(id),
    readPlatformRights(),
    look(api.GET("/api/teams/{team_id}/guardrails", path)),
    look(api.GET("/api/teams/{team_id}/guardrail-groups", path)),
    look(api.GET("/api/teams/{team_id}/policies", path)),
    look(api.GET("/api/teams/{team_id}/members", path)),
    look(api.GET("/api/teams/{team_id}/models", path)),
  ]);
  const rights = new Rights(permissions);
  const mayEdit = rights.has("guardrails.edit");
  const mayRuleAll = team.is_platform && platform.has("platform.guardrails.manage");
  const allTeams = mayRuleAll ? await look(api.GET("/api/platform/teams")) : undefined;
  const ofAll = team.is_platform && platform.has("platform.usage.read");
  const findings = !ofAll && !rights.has("usage.read") ? null : await readFindings(id, ofAll);
  const own = groups.filter((group) => !group.owner);
  return (
    <>
      <PageHead
        title="Guardrails"
        about="What the gateway checks: in questions before a model sees them, in answers before the caller does, and in what goes to tools and comes back."
      />
      {policies.companys.length > 0 && <CompanyPolicies policies={policies.companys} />}
      <Card title="For every request" about="These two always run, before anything is kept.">
        <SavedForm change={setGuardrails.bind(null, id)} submit="Save" mayEdit={mayEdit}>
          <fieldset className="grid gap-3">
            <legend className="mb-3 font-medium">Personal data: phone numbers, email addresses, Aadhaar, PAN</legend>
            {PII_MODES.map(({ mode, name, about }) => (
              <label key={mode} className="flex items-start gap-2.5">
                <input
                  type="radio"
                  name="pii_mode"
                  value={mode}
                  defaultChecked={guardrails.pii_mode === mode}
                  className="accent-accent-fill mt-0.5 size-4 shrink-0"
                />
                <span>
                  {name}
                  <span className="text-muted block text-xs">{about}</span>
                </span>
              </label>
            ))}
            <p className="text-muted text-xs">
              There is no “off”. Providers of free models may keep what they are sent.
            </p>
          </fieldset>
          <TextArea
            label="Blocked topics"
            name="blocked_topics"
            rows={5}
            defaultValue={guardrails.blocked_topics.join("\n")}
            placeholder={"lottery\nmedical advice"}
            hint="One in each line, at most 20. A request with one of these words is refused."
          />
          <CheckBox
            label="Repair answers in the wrong form"
            name="schema_repair"
            defaultChecked={guardrails.schema_repair}
            hint="When the caller asked for a certain JSON form and the answer has another one, the model is asked once more."
          />
        </SavedForm>
      </Card>
      <Policies
        team={id}
        policies={policies.own}
        groups={groups.filter((group) => group.has_team)}
        people={Object.fromEntries(members.map((member) => [member.id, member.email ?? member.name]))}
        allTeams={allTeams?.map((one) => ({ id: one.id, name: one.name }))}
        mayEdit={mayEdit}
      />
      <Groups
        team={id}
        groups={groups}
        askable={models.filter((one) => one.has_team && one.is_approved)}
        mayEdit={mayEdit}
      />
      {mayEdit && rights.has("messages.read") && own.length > 0 && (
        <TryGroup team={id} groups={own.map((group) => ({ id: group.id, name: group.name }))} />
      )}
      {findings && (
        <WhatTheyFound
          findings={findings}
          policies={Object.fromEntries([...policies.own, ...policies.companys].map((one) => [one.id, one.name]))}
          hasTeams={ofAll}
        />
      )}
    </>
  );
}

/** Null: the traces cannot be read at the moment. Everything else on the page works without them. */
async function readFindings(team_id: string, ofAll: boolean): Promise<Findings | null> {
  const api = await controlPlane();
  const answer = ofAll
    ? await api.GET("/api/platform/guardrail-findings")
    : await api.GET("/api/teams/{team_id}/guardrail-findings", { params: { path: { team_id } } });
  return answer.data ?? null;
}
