import { removeLimit, saveLimit } from "@/app/teams/[team]/budgets/actions";
import { AimFields, describeAim } from "@/app/teams/[team]/guardrails/aim-fields";
import { Badge } from "@/components/badge";
import { Card } from "@/components/card";
import { FormDialog } from "@/components/dialog";
import { CheckBox, Choice, Field } from "@/components/field";
import { Meter } from "@/components/meter";
import { NothingHere } from "@/components/nothing-here";
import { Cell, Row, Table } from "@/components/table";
import type { CompanyLimit, Limit } from "@/control-plane/schema";
import { describeAmounts, FOR_EACH, nearest, PERIODS } from "@/words/limits";
import { share, typedRupees } from "@/words/numbers";

/** Limits that the Platform team made. A team sees that they are there, and cannot change them. */
export function CompanyLimits({ limits }: { limits: CompanyLimit[] }) {
  return (
    <Card
      title="Limits of the company"
      about="They count for your team too, and only the Platform team can change them."
      isFlush
    >
      <Table label="Limits of the company" columns={["Name", "Limit", "Used by your team"]}>
        {limits.map((limit) => (
          <Row key={limit.id}>
            <Cell>
              <span className="font-medium">{limit.name}</span> {limit.only_warns && <Badge>only warns</Badge>}
            </Cell>
            <Cell isWide>
              {describeAmounts(limit)}, {FOR_EACH[limit.for_each].name}
            </Cell>
            <Cell isWide>{limit.for_each === "team" ? <Use of={limit} used={limit} /> : "–"}</Cell>
          </Row>
        ))}
      </Table>
    </Card>
  );
}

type Choices = {
  team: string;
  people: Record<string, string>; // id -> email
  allTeams?: { id: string; name: string }[]; // only for who may set limits for them
};
type Parts = Choices & { limits: Limit[]; mayEdit: boolean };

export function Limits({ limits, mayEdit, ...choices }: Parts) {
  const columns = ["Name", "Limit", "For", "Used now", ...(mayEdit ? [{ name: "Actions", isHidden: true }] : [])];
  return (
    <Card
      title="More limits"
      about="For each person, application, model or provider account, or for some requests only. A request must fit into all of them."
      isFlush
      actions={mayEdit && <LimitDialog {...choices} />}
    >
      {limits.length === 0 ? (
        <NothingHere title="No limit yet">For example: each person may spend ₹200 a day.</NothingHere>
      ) : (
        <Table label="More limits" columns={columns}>
          {limits.map((limit) => (
            <Row key={limit.id}>
              <Cell>
                <span className="font-medium">{limit.name}</span> {limit.only_warns && <Badge>only warns</Badge>}
              </Cell>
              <Cell isWide>
                {describeAmounts(limit)}, {FOR_EACH[limit.for_each].name}
              </Cell>
              <Cell isWide>{describeAim(limit, choices.people)}</Cell>
              <Cell isWide>
                <UsedBy limit={limit} />
              </Cell>
              {mayEdit && (
                <Cell>
                  {(limit.covers === "own" || choices.allTeams) && (
                    <div className="flex justify-end gap-1">
                      <LimitDialog {...choices} limit={limit} />
                      <FormDialog
                        open="Remove"
                        of={limit.name}
                        isSmall
                        look="danger"
                        title={`Remove the limit ${limit.name}?`}
                        about="From the next second on it stops nobody any more. What was used stays in the usage of the team."
                        change={removeLimit.bind(null, choices.team, limit.id)}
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

const SHOWN_AT_ONCE = 3;

/** Those with the most first. */
export function UsedBy({ limit }: { limit: Limit }) {
  if (limit.period === "minute") return <span className="text-muted">begins anew each minute</span>;
  const used = limit.used_by ?? [];
  if (used.length === 0) return <span className="text-muted">nothing yet</span>;
  const line = (one: (typeof used)[number], place: number) => (
    <li key={place} className="grid gap-1">
      {limit.for_each !== "together" && <span className="text-xs font-medium">{one.subject}</span>}
      <Use of={limit} used={one} />
    </li>
  );
  return (
    <div className="grid gap-2">
      <ul className="grid gap-2">{used.slice(0, SHOWN_AT_ONCE).map(line)}</ul>
      {used.length > SHOWN_AT_ONCE && (
        <details>
          <summary className="text-muted cursor-pointer text-xs">{used.length - SHOWN_AT_ONCE} more</summary>
          <ul className="mt-2 grid gap-2">{used.slice(SHOWN_AT_ONCE).map(line)}</ul>
        </details>
      )}
    </div>
  );
}

type UseParts = { of: Parameters<typeof nearest>[0]; used: Parameters<typeof nearest>[1] };

export function Use({ of, used }: UseParts) {
  const one = nearest(of, used);
  return (
    <span className="grid gap-1">
      <span className="text-muted flex justify-between gap-3 text-xs tabular-nums">
        <span>{one.words}</span>
        <span>{share(one.used, one.limit)}</span>
      </span>
      <Meter used={one.used} limit={one.limit} />
    </span>
  );
}

function LimitDialog({ team, people, allTeams, limit }: Choices & { limit?: Limit }) {
  return (
    <FormDialog
      open={limit ? "Change" : "New limit"}
      of={limit?.name}
      look={limit ? "plain" : "main"}
      isSmall={!!limit}
      title={limit ? `Change ${limit.name}` : "New limit"}
      about="It counts from now on. Whichever amount is reached first stops the requests."
      change={saveLimit.bind(null, team, limit?.id ?? null)}
      submit="Save"
    >
      <Field
        label="Name"
        name="name"
        defaultValue={limit?.name}
        maxLength={100}
        placeholder="Each person, each day"
        hint="A refused caller reads it."
        required
      />
      <Choice
        label="Who has it"
        name="for_each"
        defaultValue={limit?.for_each ?? "person"}
        hint="Each one has the whole amount for themselves."
      >
        {Object.entries(FOR_EACH).map(([value, { choice }]) => (
          <option key={value} value={value}>
            {choice}
          </option>
        ))}
      </Choice>
      <Choice
        label="How long"
        name="period"
        defaultValue={limit?.period ?? "day"}
        hint="By the calendar and clock of India. A week begins on Monday."
      >
        {Object.entries(PERIODS).map(([value, name]) => (
          <option key={value} value={value}>
            {name}
          </option>
        ))}
      </Choice>
      <Field
        label="Rupees"
        name="rupees"
        inputMode="decimal"
        defaultValue={typedRupees(limit?.limit_micro_inr)}
        hint="Empty: no limit in rupees."
      />
      <Field label="Tokens" name="tokens" inputMode="numeric" defaultValue={limit?.limit_tokens ?? ""} />
      <Field label="Requests" name="requests" inputMode="numeric" defaultValue={limit?.limit_requests ?? ""} />
      <AimFields aim={limit} people={people} allTeams={allTeams} example="application = night-report" isLimit />
      <CheckBox
        label="Only warn"
        name="only_warns"
        hint="Nobody is refused. There are alerts at 75, 90, 95 and 100% all the same."
        defaultChecked={limit?.only_warns}
      />
    </FormDialog>
  );
}
