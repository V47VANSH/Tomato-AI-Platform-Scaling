import { removePolicy, savePolicy } from "@/app/teams/[team]/guardrails/actions";
import { CoverFields } from "@/app/teams/[team]/guardrails/cover-fields";
import { Badge } from "@/components/badge";
import { Card } from "@/components/card";
import { FormDialog } from "@/components/dialog";
import { CheckBox, Choice, Field, TextArea } from "@/components/field";
import { NothingHere } from "@/components/nothing-here";
import { Cell, Row, Table } from "@/components/table";
import type { CompanyPolicy, GuardrailGroup, Policy } from "@/control-plane/schema";
import { describeKinds, describePlaces, PLACES } from "@/words/checks";
import { describeConditions, writeConditions } from "@/words/conditions";

/** Rules that the Platform team made. A team sees that they are there, and cannot change them. */
export function CompanyPolicies({ policies }: { policies: CompanyPolicy[] }) {
  return (
    <Card
      title="Rules of the company"
      about="They count for your team too, and only the Platform team can change them."
      isFlush
    >
      <Table label="Rules of the company" columns={["Name", "Looks for", "Where"]}>
        {policies.map((policy) => (
          <Row key={policy.id}>
            <Cell>
              <span className="font-medium">{policy.name}</span> {policy.only_watches && <Badge>only watches</Badge>}
            </Cell>
            <Cell isWide>{describeKinds(policy.kinds)}</Cell>
            <Cell isWide>{describePlaces(policy.places)}</Cell>
          </Row>
        ))}
      </Table>
    </Card>
  );
}

type Choices = {
  team: string;
  groups: GuardrailGroup[]; // that the team may use
  people: Record<string, string>; // id -> email
  allTeams?: { id: string; name: string }[]; // only for who may make rules for them
};
type Parts = Choices & { policies: Policy[]; mayEdit: boolean };

export function Policies({ policies, mayEdit, ...choices }: Parts) {
  const { team, groups, people, allTeams } = choices;
  const columns = ["Name", "Group", "Where", "For", ...(mayEdit ? [{ name: "Actions", isHidden: true }] : [])];
  return (
    <Card
      title="Policies"
      about="When a group runs. All policies that apply to a request must be content with it."
      isFlush
      actions={mayEdit && groups.length > 0 && <PolicyDialog {...choices} />}
    >
      {policies.length === 0 ? (
        <NothingHere title="No policy yet">
          {groups.length > 0 ? "Say when one of your groups runs." : "First make a group of checks, below."}
        </NothingHere>
      ) : (
        <Table label="Policies" columns={columns}>
          {policies.map((policy) => (
            <Row key={policy.id}>
              <Cell>
                <span className="font-medium">{policy.name}</span>{" "}
                {!policy.is_on ? <Badge tone="warning">off</Badge> : policy.only_watches && <Badge>only watches</Badge>}
              </Cell>
              <Cell>
                <code>{policy.group_name}</code>
              </Cell>
              <Cell isWide>{describePlaces(policy.places)}</Cell>
              <Cell isWide>{describeAim(policy, people)}</Cell>
              {mayEdit && (
                <Cell>
                  {(policy.covers === "own" || allTeams) && (
                    <div className="flex justify-end gap-1">
                      <PolicyDialog {...choices} policy={policy} />
                      <FormDialog
                        open="Remove"
                        of={policy.name}
                        isSmall
                        look="danger"
                        title={`Remove the policy ${policy.name}?`}
                        about="Nothing is checked for it any more, from the next second on. You can also switch it off."
                        change={removePolicy.bind(null, team, policy.id)}
                        submit="Remove"
                        isDanger
                      />
                    </div>
                  )}
                </Cell>
              )}
            </Row>
          ))}
        </Table>
      )}
    </Card>
  );
}

function describeAim({ covers, chosen_teams, only_for, exceptions }: Policy, people: Record<string, string>): string {
  const count = chosen_teams.length;
  const chosen = count === 1 ? "one chosen team" : `${count} chosen teams`;
  const words = [covers === "all" ? "all teams" : covers === "chosen" ? chosen : "every request of this team"];
  for (const condition of describeConditions(withEmails(only_for, people))) words.push(`only ${condition}`);
  for (const condition of describeConditions(withEmails(exceptions, people))) words.push(`not ${condition}`);
  return words.join("; ");
}

/** The database knows people by their id. */
function withEmails(conditions: Policy["only_for"], people: Record<string, string>): Policy["only_for"] {
  return conditions.map((condition) =>
    condition.about === "person" ? { ...condition, values: condition.values.map((id) => people[id] ?? id) } : condition,
  );
}

const CONDITION_HINT =
  "One in each line. application, environment, person (by email), model and route are known. Every other name is a label of the request.";

function PolicyDialog({ team, groups, people, allTeams, policy }: Choices & { policy?: Policy }) {
  const isGone = policy && !groups.some((group) => group.id === policy.group_id); // it was taken back from the team
  return (
    <FormDialog
      open={policy ? "Change" : "New policy"}
      of={policy?.name}
      look={policy ? "plain" : "main"}
      isSmall={!!policy}
      title={policy ? `Change ${policy.name}` : "New policy"}
      change={savePolicy.bind(null, team, policy?.id ?? null)}
      submit="Save"
    >
      <Field
        label="Name"
        name="name"
        defaultValue={policy?.name}
        maxLength={100}
        placeholder="No keys in answers"
        hint="A refused caller reads it."
        required
      />
      <Choice label="Group of checks" name="group_id" defaultValue={policy?.group_id}>
        {isGone && <option value={policy.group_id}>{policy.group_name}</option>}
        {groups.map(({ id, name }) => (
          <option key={id} value={id}>
            {name}
          </option>
        ))}
      </Choice>
      <fieldset className="grid gap-2">
        <legend className="mb-1.5 font-medium">Where it looks</legend>
        {Object.entries(PLACES).map(([place, { name, about }]) => (
          <CheckBox
            key={place}
            label={name}
            name="place"
            value={place}
            hint={about}
            defaultChecked={policy ? policy.places.some((one) => one === place) : place === "question"}
          />
        ))}
      </fieldset>
      {allTeams && <CoverFields teams={allTeams} covers={policy?.covers} chosen={policy?.chosen_teams} />}
      <TextArea
        label="Only for these requests"
        name="only_for"
        rows={2}
        defaultValue={policy && writeConditions(withEmails(policy.only_for, people))}
        placeholder={"environment = production\nmodel = groq-large, gemini-small"}
        hint={`All must hold. ${CONDITION_HINT}`}
      />
      <TextArea
        label="But not for these"
        name="exceptions"
        rows={2}
        defaultValue={policy && writeConditions(withEmails(policy.exceptions, people))}
        placeholder="application = security-tests"
        hint="One of them is enough."
      />
      <Field
        label="What a refused caller reads"
        name="message"
        defaultValue={policy?.message}
        maxLength={500}
        placeholder="the usual words"
      />
      <CheckBox
        label="Only watch"
        name="only_watches"
        hint="It writes into the traces what it would have done, and changes nothing. Good for the first days."
        defaultChecked={policy?.only_watches}
      />
      <CheckBox label="Switched on" name="is_on" defaultChecked={policy?.is_on ?? true} />
    </FormDialog>
  );
}
