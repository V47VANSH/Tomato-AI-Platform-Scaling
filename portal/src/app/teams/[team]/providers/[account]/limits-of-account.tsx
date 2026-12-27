import Link from "next/link";

import { saveLimit } from "@/app/teams/[team]/budgets/actions";
import { UsedBy } from "@/app/teams/[team]/budgets/limits";
import { Card } from "@/components/card";
import { FormDialog } from "@/components/dialog";
import { CheckBox, Choice, Field } from "@/components/field";
import { NothingHere } from "@/components/nothing-here";
import { Cell, Row, Table } from "@/components/table";
import type { Limit, ProviderAccount } from "@/control-plane/schema";
import { describeAmounts, limitsOfAccount, PERIODS } from "@/words/limits";

type Parts = {
  account: ProviderAccount;
  team: string; // whose limits these are
  limits: Limit[]; // all of this team
  mayAdd: boolean;
  isForAllTeams: boolean; // the Platform team's account is used by everybody, so its limit counts for everybody
};

/** What may be used of this account, and so of its key: all of its models count together. */
export function LimitsOfAccount({ account, team, limits, mayAdd, isForAllTeams }: Parts) {
  const ours = limitsOfAccount(limits, account.name);
  return (
    <Card
      title="Limits of this account"
      about="All models of the account count together. When one is used up, the gateway asks the next model of the route that belongs to another account."
      isFlush
      actions={mayAdd && <NewLimit account={account} team={team} isForAllTeams={isForAllTeams} />}
    >
      {ours.length === 0 ? (
        <NothingHere title="No limit yet">For example: at most ₹500 a day, or 900 requests a day.</NothingHere>
      ) : (
        <Table label="Limits of this account" columns={["Name", "Limit", "Used now"]}>
          {ours.map((limit) => (
            <Row key={limit.id}>
              <Cell>
                <Link
                  href={`/teams/${team}/budgets`}
                  prefetch={false}
                  className="font-medium underline underline-offset-4"
                >
                  {limit.name}
                </Link>
              </Cell>
              <Cell isWide>
                {describeAmounts(limit)}
                {limit.only_warns && ", only warns"}
              </Cell>
              <Cell isWide>
                <UsedBy limit={limit} />
              </Cell>
            </Row>
          ))}
        </Table>
      )}
    </Card>
  );
}

function NewLimit({ account, team, isForAllTeams }: Pick<Parts, "account" | "team" | "isForAllTeams">) {
  return (
    <FormDialog
      open="New limit"
      isSmall
      title={`Limit ${account.name}`}
      about="It counts from now on. Whichever amount is reached first stops the requests to this account."
      change={saveLimit.bind(null, team, null)}
      submit="Save"
    >
      <input type="hidden" name="for_each" value="together" />
      <input type="hidden" name="covers" value={isForAllTeams ? "all" : "own"} />
      <input type="hidden" name="only_for" value={`provider = ${account.name}`} />
      <Field label="Name" name="name" maxLength={100} defaultValue={`${account.name}, each day`} required />
      <Choice label="How long" name="period" defaultValue="day" hint="By the calendar and clock of India.">
        {Object.entries(PERIODS).map(([value, name]) => (
          <option key={value} value={value}>
            {name}
          </option>
        ))}
      </Choice>
      <Field label="Rupees" name="rupees" inputMode="decimal" hint="Empty: no limit in rupees." />
      <Field label="Tokens" name="tokens" inputMode="numeric" />
      <Field label="Requests" name="requests" inputMode="numeric" />
      <CheckBox
        label="Only warn"
        name="only_warns"
        hint="Nobody is refused. There are alerts at 75, 90, 95 and 100% all the same."
      />
    </FormDialog>
  );
}
