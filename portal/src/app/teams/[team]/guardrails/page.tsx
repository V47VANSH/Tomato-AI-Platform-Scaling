import type { Metadata } from "next";

import { setGuardrails } from "@/app/teams/[team]/guardrails/actions";
import type { TeamPage } from "@/app/teams/[team]/layout";
import { Card } from "@/components/card";
import { CheckBox, TextArea } from "@/components/field";
import { PageHead } from "@/components/page-head";
import { SavedForm } from "@/components/saved-form";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, Rights } from "@/control-plane/frame";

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
  const [{ permissions }, guardrails] = await Promise.all([
    readFrame(id),
    look((await controlPlane()).GET("/api/teams/{team_id}/guardrails", path)),
  ]);
  const mayEdit = new Rights(permissions).has("guardrails.edit");
  return (
    <>
      <PageHead
        title="Guardrails"
        about="What the gateway checks in every request of this team, before a model sees it and before anything is kept."
      />
      <Card>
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
    </>
  );
}
