import { removeRule, saveRule } from "@/app/teams/[team]/approvals/actions";
import { AimFields, describeAim } from "@/app/teams/[team]/guardrails/aim-fields";
import { Badge } from "@/components/badge";
import { Card } from "@/components/card";
import { FormDialog } from "@/components/dialog";
import { CheckBox, Choice, Field, TextArea } from "@/components/field";
import { NothingHere } from "@/components/nothing-here";
import { Cell, Row, Table } from "@/components/table";
import type { CompanyToolRule, ToolRule } from "@/control-plane/schema";
import { describeRule, writeDemands } from "@/words/tool-rules";
import { type Effect, EFFECTS } from "@/words/tools";

const OUTCOMES = {
  ask: { name: "a person decides", choice: "Wait until a person has decided", tone: "warning" },
  refuse: { name: "never", choice: "Never happen", tone: "bad" },
} as const;

/** Rules that the Platform team made. A team sees that they are there, and cannot change them. */
export function CompanyRules({ rules }: { rules: CompanyToolRule[] }) {
  return (
    <Card
      title="Rules of the company"
      about="They count for your team too, and only the Platform team can change them."
      isFlush
    >
      <Table label="Rules of the company" columns={["Name", "Calls of", "They"]}>
        {rules.map((rule) => (
          <Row key={rule.id}>
            <Cell>
              <span className="font-medium">{rule.name}</span>
            </Cell>
            <Cell isWide>{describeRule(rule)}</Cell>
            <Cell>
              <Badge tone={OUTCOMES[rule.outcome].tone}>{OUTCOMES[rule.outcome].name}</Badge>
            </Cell>
          </Row>
        ))}
      </Table>
    </Card>
  );
}

type Choices = {
  team: string;
  people: Record<string, string>; // id -> email
  allTeams?: { id: string; name: string }[]; // only for who may make rules for them
};

export function Rules({ rules, mayEdit, ...choices }: Choices & { rules: ToolRule[]; mayEdit: boolean }) {
  const columns = ["Name", "Calls of", "For", "They", ...(mayEdit ? [{ name: "Actions", isHidden: true }] : [])];
  return (
    <Card
      title="Rules"
      about="A rule can only make things stricter. It never lets somebody use a tool that they have no access to."
      isFlush
      actions={mayEdit && <RuleDialog {...choices} />}
    >
      {rules.length === 0 ? (
        <NothingHere title="No rule yet">For example: a refund above ₹500 waits for a person.</NothingHere>
      ) : (
        <Table label="Rules" columns={columns}>
          {rules.map((rule) => (
            <Row key={rule.id}>
              <Cell>
                <span className="font-medium">{rule.name}</span>
              </Cell>
              <Cell isWide>{describeRule(rule)}</Cell>
              <Cell isWide>{describeAim(rule, choices.people)}</Cell>
              <Cell>
                <Badge tone={OUTCOMES[rule.outcome].tone}>{OUTCOMES[rule.outcome].name}</Badge>
              </Cell>
              {mayEdit && (
                <Cell>
                  {(rule.covers === "own" || choices.allTeams) && (
                    <div className="flex justify-end gap-1">
                      <RuleDialog {...choices} rule={rule} />
                      <FormDialog
                        open="Remove"
                        of={rule.name}
                        isSmall
                        look="danger"
                        title={`Remove the rule ${rule.name}?`}
                        about="From the next second on it stops no call any more."
                        change={removeRule.bind(null, choices.team, rule.id)}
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

function RuleDialog({ team, people, allTeams, rule }: Choices & { rule?: ToolRule }) {
  return (
    <FormDialog
      open={rule ? "Change" : "New rule"}
      of={rule?.name}
      look={rule ? "plain" : "main"}
      isSmall={!!rule}
      title={rule ? `Change ${rule.name}` : "New rule"}
      about="It counts from the next second on, also for calls that somebody has approved already."
      change={saveRule.bind(null, team, rule?.id ?? null)}
      submit="Save"
    >
      <Field
        label="Name"
        name="name"
        defaultValue={rule?.name}
        maxLength={100}
        placeholder="Refunds above ₹500"
        hint="Whoever decides reads it."
        required
      />
      <Choice label="Such calls" name="outcome" defaultValue={rule?.outcome ?? "ask"}>
        {Object.entries(OUTCOMES).map(([value, { choice }]) => (
          <option key={value} value={value}>
            {choice}
          </option>
        ))}
      </Choice>
      <TextArea
        label="Tools"
        name="tools"
        rows={2}
        defaultValue={rule?.tools.join("\n")}
        placeholder={"orders-shop/refund_order\nmails/*"}
        hint="One in each line: the server, a slash and the tool, or * for all of its tools. Empty: every tool."
      />
      <fieldset className="grid gap-2">
        <legend className="mb-1.5 font-medium">Only what does this</legend>
        {(Object.keys(EFFECTS) as Effect[]).map((effect) => (
          <CheckBox
            key={effect}
            label={EFFECTS[effect].about}
            name="effect"
            value={effect}
            defaultChecked={rule?.effects.includes(effect)}
          />
        ))}
      </fieldset>
      <TextArea
        label="Only with these values"
        name="arguments"
        rows={2}
        defaultValue={rule && writeDemands(rule.arguments)}
        placeholder={"amount > 500\nbody.country != IN"}
        hint="One in each line, with >, <, = or !=. All must hold. A call without such a value counts too, so nobody gets around the rule."
      />
      <AimFields aim={rule} people={people} allTeams={allTeams} example="application = night-report" />
    </FormDialog>
  );
}
