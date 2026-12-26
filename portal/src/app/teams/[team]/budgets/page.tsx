import type { Metadata } from "next";
import Link from "next/link";

import { askForBiggerCap, removeBudget, setBudget, setCap } from "@/app/teams/[team]/budgets/actions";
import { Alerts, Channels } from "@/app/teams/[team]/budgets/alerts";
import { CompanyLimits, Limits } from "@/app/teams/[team]/budgets/limits";
import type { TeamPage } from "@/app/teams/[team]/layout";
import { Card } from "@/components/card";
import { FormDialog } from "@/components/dialog";
import { Field, TextArea } from "@/components/field";
import { Meter } from "@/components/meter";
import { PageHead } from "@/components/page-head";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, readPlatformRights, Rights } from "@/control-plane/frame";
import type { BiggerCap, BudgetInUse } from "@/control-plane/schema";
import { count, rupees, share, typedRupees } from "@/words/numbers";

export const metadata: Metadata = { title: "Budgets and rate limits" };

const PERIODS = [
  { period: "day", name: "Each day", begins: "It begins again at midnight, India's time." },
  { period: "month", name: "Each month", begins: "It begins again on the first of the month, India's time." },
  { period: "total", name: "In total", begins: "It never begins again." },
] as const;

export default async function BudgetsPage({ params }: TeamPage) {
  const { team: id } = await params;
  const path = { params: { path: { team_id: id } } };
  const api = await controlPlane();
  const [{ team, permissions }, platform, budgets, requests, limits, channels, members] = await Promise.all([
    readFrame(id),
    readPlatformRights(),
    look(api.GET("/api/teams/{team_id}/budgets", path)),
    look(api.GET("/api/teams/{team_id}/change-requests", path)),
    look(api.GET("/api/teams/{team_id}/limits", path)),
    look(api.GET("/api/teams/{team_id}/alert-channels", path)),
    look(api.GET("/api/teams/{team_id}/members", path)),
  ]);
  const wishes = requests.filter((one) => one.status === "waiting").map((one) => one.proposal);
  const wishFor = (period: string) =>
    wishes.find((wish): wish is BiggerCap => wish.kind === "budget_cap" && wish.period === period);
  const rights = new Rights(permissions);
  const mayEdit = rights.has("budgets.edit");
  const maySetCaps = platform.has("platform.budget_caps.manage");
  const allTeams = team.is_platform && maySetCaps ? await look(api.GET("/api/platform/teams")) : undefined;
  const maySeeUsage = rights.has("usage.read") || platform.has("platform.usage.read");
  const alerts = maySeeUsage ? await look(api.GET("/api/teams/{team_id}/alerts", path)) : null;
  return (
    <>
      <PageHead
        title="Budgets and rate limits"
        about="When a budget is used up, the gateway refuses this team's requests until it begins again or somebody raises it."
      />
      <div className="grid gap-4 xl:grid-cols-3">
        {PERIODS.map((one) => {
          const budget = budgets.find(({ period }) => period === one.period);
          return (
            <Budget
              key={one.period}
              team={id}
              {...one}
              budget={budget}
              wish={wishFor(one.period)}
              mayEdit={mayEdit}
              maySetCaps={maySetCaps}
            />
          );
        })}
      </div>
      {limits.companys.length > 0 && <CompanyLimits limits={limits.companys} />}
      <Limits
        team={id}
        limits={limits.own}
        people={Object.fromEntries(members.map((member) => [member.id, member.email ?? member.name]))}
        allTeams={allTeams?.map((one) => ({ id: one.id, name: one.name }))}
        mayEdit={mayEdit}
      />
      {alerts && <Alerts alerts={alerts} />}
      <Channels team={id} channels={channels} mayEdit={mayEdit} />
      <Card title="Requests a minute">
        <p className="text-muted max-w-2xl">
          Each key can have a limit of its own. It is set{" "}
          <Link href={`/teams/${id}/keys`} prefetch={false} className="text-ink underline underline-offset-4">
            where the keys are
          </Link>
          . A person in the playground may ask 60 times a minute.
        </p>
      </Card>
    </>
  );
}

type Parts = (typeof PERIODS)[number] & {
  team: string;
  budget: BudgetInUse | undefined;
  wish: BiggerCap | undefined; // that waits for a decision
  mayEdit: boolean;
  maySetCaps: boolean;
};

function Budget({ team, period, name, begins, budget, wish, mayEdit, maySetCaps }: Parts) {
  const limit = budget?.limit_micro_inr ?? null;
  const tokens = budget?.limit_tokens ?? null;
  const cap = budget?.cap_micro_inr ?? null;
  const isSet = limit !== null || tokens !== null;
  return (
    <Card title={name} about={begins}>
      <div className="grid gap-5">
        <Limit title="Rupees" used={budget?.spent_micro_inr ?? 0} limit={limit} write={rupees} />
        <Limit title="Tokens" used={budget?.spent_tokens ?? 0} limit={tokens} write={count} />
        <p className="text-muted text-xs">
          {cap === null ? "The Platform team has set no cap." : `The Platform team allows at most ${rupees(cap)}.`}{" "}
          {wish && (
            <Link href={`/teams/${team}/change-requests`} prefetch={false} className="text-ink underline">
              {rupees(wish.to_micro_inr)} was asked for and waits.
            </Link>
          )}
        </p>
        <div className="flex flex-wrap gap-2">
          {mayEdit && (
            <FormDialog
              open={isSet ? "Change" : "Set a budget"}
              of={name}
              title={`Budget: ${name.toLowerCase()}`}
              about="Whichever of the two is reached first stops the requests."
              change={setBudget.bind(null, team, period)}
              submit="Save"
            >
              <Field
                label="Rupees"
                name="rupees"
                inputMode="decimal"
                defaultValue={typedRupees(limit)}
                hint="Empty: no limit in rupees."
              />
              <Field
                label="Tokens"
                name="tokens"
                inputMode="numeric"
                defaultValue={tokens ?? ""}
                hint="Empty: no limit in tokens."
              />
            </FormDialog>
          )}
          {mayEdit && isSet && cap === null && (
            <FormDialog
              open="Remove"
              of={name}
              look="danger"
              title="Remove this budget?"
              about="Then nothing stops the spending in this time."
              change={removeBudget.bind(null, team, period)}
              submit="Remove"
              isDanger
            />
          )}
          {mayEdit && cap !== null && !wish && (
            <FormDialog
              open="Ask for a bigger cap"
              of={name}
              title="Ask for a bigger cap"
              about={`Today it is ${rupees(cap)}. Somebody of the Platform team decides, never the person who asks.`}
              change={askForBiggerCap.bind(null, team, period)}
              submit="Ask"
            >
              <Field label="New cap in ₹" name="cap" inputMode="decimal" required />
              <TextArea label="Why" name="note" rows={3} maxLength={500} required />
            </FormDialog>
          )}
          {maySetCaps && (
            <FormDialog
              open="Set the cap"
              of={name}
              title={`The cap: ${name.toLowerCase()}`}
              about="A budget above the new cap is lowered to it."
              change={setCap.bind(null, team, period)}
              submit="Save"
            >
              <Field label="Cap in ₹" name="cap" inputMode="decimal" defaultValue={typedRupees(cap)} required />
            </FormDialog>
          )}
        </div>
      </div>
    </Card>
  );
}

type LimitParts = { title: string; used: number; limit: number | null; write: (number: number) => string };

function Limit({ title, used, limit, write }: LimitParts) {
  return (
    <div className="grid gap-1.5">
      <div className="flex items-baseline justify-between gap-2">
        <span className="text-muted text-xs font-medium">{title}</span>
        {limit !== null && <span className="text-muted text-xs tabular-nums">{share(used, limit)}</span>}
      </div>
      <p>
        <strong className="text-lg font-semibold">{write(used)}</strong>{" "}
        <span className="text-muted">{limit === null ? "used, no limit" : `of ${write(limit)}`}</span>
      </p>
      <Meter used={used} limit={limit} />
    </div>
  );
}
