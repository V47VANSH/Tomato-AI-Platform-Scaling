import Link from "next/link";

import { changeTeam, createTeam, giveAdmin, setMonthCap, setRefundRules } from "@/app/teams/[team]/teams/actions";
import { Badge } from "@/components/badge";
import { Card } from "@/components/card";
import { FormDialog } from "@/components/dialog";
import { CheckBox, Choice, Field } from "@/components/field";
import { Meter } from "@/components/meter";
import { Cell, Row, Table } from "@/components/table";
import type { Rights } from "@/control-plane/frame";
import type { Account, TeamLine } from "@/control-plane/schema";
import { rupees, typedRupees } from "@/words/numbers";
import { USUAL_REFUND_RULES } from "@/words/refunds";

/** All teams. Only for the Platform team. */
export function Teams({ teams, people, rights }: { teams: TeamLine[]; people: Account[]; rights: Rights }) {
  return (
    <Card
      title="Teams"
      about="Open a team to see its pages. The cap is the most that a team can allow itself for a month."
      isFlush
      actions={
        rights.has("platform.teams.manage") && (
          <FormDialog open="New team" look="main" title="New team" change={createTeam} submit="Create">
            <Field label="Name" name="name" placeholder="Customer support" maxLength={100} required />
            <Field
              label="Short name"
              name="slug"
              placeholder="customer-support"
              pattern="[a-z0-9]+(-[a-z0-9]+)*"
              title="Small letters, digits and single dashes, like customer-support"
              maxLength={60}
              hint="For programs. It never changes."
              required
            />
          </FormDialog>
        )
      }
    >
      <Table
        label="Teams"
        columns={[
          "Team",
          "Admins",
          { name: "People", isNumber: true },
          { name: "Keys", isNumber: true },
          "Spent this month",
          { name: "Cap", isNumber: true },
          { name: "Actions", isHidden: true },
        ]}
      >
        {teams.map((team) => (
          <Row key={team.id}>
            <Cell>
              <Link href={`/teams/${team.id}/overview`} prefetch={false} className="font-medium hover:underline">
                {team.name}
              </Link>{" "}
              {team.is_disabled && <Badge tone="warning">disabled</Badge>}
              <code className="text-muted block font-mono text-xs">{team.slug}</code>
            </Cell>
            <Cell isWide>{team.admins.join(", ") || <Badge tone="warning">none</Badge>}</Cell>
            <Cell isNumber>{team.members}</Cell>
            <Cell isNumber>{team.keys}</Cell>
            <Cell>
              <Meter used={team.month_spent_micro_inr} limit={team.month_limit_micro_inr} />
              <span className="text-muted text-xs">
                {rupees(team.month_spent_micro_inr)}
                {team.month_limit_micro_inr !== null && ` of ${rupees(team.month_limit_micro_inr)}`}
              </span>
            </Cell>
            <Cell isNumber>{team.month_cap_micro_inr === null ? "none" : rupees(team.month_cap_micro_inr)}</Cell>
            <Cell>
              <Changes team={team} people={people} rights={rights} />
            </Cell>
          </Row>
        ))}
      </Table>
    </Card>
  );
}

function Changes({ team, people, rights }: { team: TeamLine; people: Account[]; rights: Rights }) {
  return (
    <div className="flex justify-end gap-1">
      {rights.has("platform.team_admins.assign") && !team.is_disabled && (
        <FormDialog
          open="Give an admin"
          of={team.name}
          isSmall
          title={`An admin for ${team.name}`}
          about="They manage the team's people, keys and roles from then on. The team is told that it was you."
          change={giveAdmin.bind(null, team.id)}
          submit="Make them admin"
        >
          <Choice label="Person" name="person_id" required>
            {people.map((person) => (
              <option key={person.id} value={person.id}>
                {[person.name, person.email].filter(Boolean).join(", ")}
              </option>
            ))}
          </Choice>
        </FormDialog>
      )}
      {rights.has("platform.budget_caps.manage") && (
        <FormDialog
          open="Set the cap"
          of={team.name}
          isSmall
          title={`The cap of ${team.name} for a month`}
          about="A budget above the new cap is lowered to it."
          change={setMonthCap.bind(null, team.id)}
          submit="Save"
        >
          <Field
            label="Cap in ₹"
            name="cap"
            inputMode="decimal"
            defaultValue={typedRupees(team.month_cap_micro_inr)}
            required
          />
        </FormDialog>
      )}
      {rights.has("platform.budget_caps.manage") && !team.is_platform && <RefundRules team={team} />}
      {rights.has("platform.teams.manage") && !team.is_platform && (
        <FormDialog
          open="Change"
          of={team.name}
          isSmall
          title={`Change ${team.name}`}
          change={changeTeam.bind(null, team.id)}
          submit="Save"
        >
          <Field label="Name" name="name" defaultValue={team.name} maxLength={100} required />
          <CheckBox
            label="Disabled"
            name="is_disabled"
            defaultChecked={team.is_disabled}
            hint="Its keys stop within a second and nobody can open it. Its history stays."
          />
        </FormDialog>
      )}
    </div>
  );
}

/** With this a team can give away money of the company, so the Platform team decides it. */
function RefundRules({ team }: { team: TeamLine }) {
  const rules = team.refund_rules ?? USUAL_REFUND_RULES;
  const amounts = [
    ["most_for_an_order", "For one order", rules.most_for_an_order_micro_inr],
    ["most_for_a_customer", "For one customer in 24 hours", rules.most_for_a_customer_micro_inr],
    ["most_for_an_agent", "From one agent in 24 hours", rules.most_for_an_agent_micro_inr],
  ] as const;
  return (
    <FormDialog
      open="Refunds"
      of={team.name}
      isSmall
      title={`Refunds by agents of ${team.name}`}
      about="Up to these amounts in ₹ an agent refunds without a person. Above any of them, somebody of the team decides."
      change={setRefundRules.bind(null, team.id)}
      submit="Save"
    >
      <CheckBox
        label="This team serves customers of Tomato"
        name="serves_customers"
        defaultChecked={team.refund_rules !== null}
        hint="Without it, its agents see no orders and refund nothing. The amounts below are kept only with it."
      />
      {amounts.map(([name, label, amount]) => (
        <Field key={name} label={label} name={name} inputMode="decimal" defaultValue={typedRupees(amount)} required />
      ))}
      <Field
        label="The most for one order"
        name="ceiling"
        inputMode="decimal"
        defaultValue={typedRupees(rules.ceiling_micro_inr)}
        hint="Nobody can approve more."
        required
      />
      <Field
        label="Days after the delivery"
        name="days"
        type="number"
        min={1}
        max={60}
        defaultValue={rules.days}
        required
      />
    </FormDialog>
  );
}
