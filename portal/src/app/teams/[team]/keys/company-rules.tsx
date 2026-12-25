import { changeKeyRules } from "@/app/teams/[team]/keys/actions";
import { Card } from "@/components/card";
import { CheckBox, Field } from "@/components/field";
import { SavedForm } from "@/components/saved-form";
import type { KeyRules } from "@/control-plane/schema";

/** Only on the page of the Platform team. */
export function CompanyRules({ rules, mayEdit }: { rules: KeyRules; mayEdit: boolean }) {
  return (
    <Card
      title="Rules for new keys, in all teams"
      about="Keys that exist already stay as they are, until somebody renews them."
    >
      <SavedForm change={changeKeyRules} submit="Save" mayEdit={mayEdit}>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field
            label="Longest life of a key for an application, in days"
            name="application_days"
            inputMode="numeric"
            defaultValue={rules.application_days ?? ""}
            hint="Empty: a key needs no end."
          />
          <Field
            label="Longest life of a personal key, in days"
            name="own_days"
            type="number"
            min={1}
            max={90}
            defaultValue={rules.own_days}
            required
          />
        </div>
        <CheckBox
          label="Somebody has to answer for an application before it gets a key"
          name="needs_owner"
          defaultChecked={rules.needs_owner}
        />
      </SavedForm>
    </Card>
  );
}
