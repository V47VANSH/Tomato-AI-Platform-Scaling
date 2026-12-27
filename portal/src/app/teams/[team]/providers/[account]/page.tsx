import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { AccountActions } from "@/app/teams/[team]/providers/[account]/account-actions";
import { LimitsOfAccount } from "@/app/teams/[team]/providers/[account]/limits-of-account";
import { ModelsOfAccount } from "@/app/teams/[team]/providers/[account]/models-of-account";
import { AccountState } from "@/app/teams/[team]/providers/account-state";
import { ButtonLink } from "@/components/button";
import { Card } from "@/components/card";
import { Facts } from "@/components/facts";
import { Notice } from "@/components/notice";
import { PageHead } from "@/components/page-head";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, readPlatformRights, Rights } from "@/control-plane/frame";
import type { ProviderAccount } from "@/control-plane/schema";
import { DATA_LEVELS, FORMATS } from "@/words/providers";

export const metadata: Metadata = { title: "Provider account" };

type Address = { params: Promise<{ team: string; account: string }> };

/** One account: where it leads, what may be sent there, and its models. */
export default async function AccountPage({ params }: Address) {
  const { team: id, account: account_id } = await params;
  const api = await controlPlane();
  const path = { params: { path: { team_id: id } } };
  const [{ team, permissions }, platform, known, limits] = await Promise.all([
    readFrame(id),
    readPlatformRights(),
    look(api.GET("/api/teams/{team_id}/known-providers", path)),
    look(api.GET("/api/teams/{team_id}/limits", path)),
  ]);
  const seesAll = team.is_platform && platform.has("platform.settings.read");
  const accounts = await look(
    seesAll ? api.GET("/api/platform/provider-accounts") : api.GET("/api/teams/{team_id}/provider-accounts", path),
  );
  const account = accounts.find((one) => one.id === account_id);
  if (!account) notFound();

  const isOurs = account.team_id === id; // the Platform team also sees those of others, and does less with them
  const rights = new Rights(isOurs ? permissions : []);
  const vendor = known.vendors.find((one) => one.id === account.vendor);
  const may = {
    prepare: rights.has("accounts.prepare") && !account.waiting_request, // while somebody decides, it stays as it is
    manage: rights.has("accounts.manage"),
    price: team.is_platform && platform.has("platform.prices.manage"),
    runPlatform: team.is_platform && platform.has("platform.providers.manage"),
  };
  const isForAllTeams = isOurs && team.is_platform;
  const mayLimit = rights.has("budgets.edit") && (!isForAllTeams || platform.has("platform.budget_caps.manage"));
  return (
    <>
      <PageHead
        title={account.name}
        about={
          <>
            Provider account of the team {account.team} <AccountState account={account} />
          </>
        }
        actions={
          <>
            {isOurs && <ButtonLink href={`/teams/${id}/things/${account.id}`}>Who may use it</ButtonLink>}
            <AccountActions account={account} vendor={vendor} may={may} />
          </>
        }
      />
      <NextStep account={account} team={id} isOfThePlatform={isForAllTeams} />
      <Card title="Where it leads">
        <Facts
          facts={[
            ["Provider", vendor?.name ?? (account.format === "web_service" ? "A web service" : "A server of our own")],
            ["Address", <code key="address">{account.base_url}</code>],
            ["Asked in", FORMATS[account.format]],
            ["Key", describeKey(account)],
            ["More headers", account.header_names.join(", ") || "none"],
            ["Data up to", DATA_LEVELS[account.data_level].about],
            ...(account.is_custom ? ([["Prepared by", account.preparer ?? "somebody who left"]] as const) : []),
          ].map(([name, value]) => [name as string, value])}
        />
      </Card>
      {isOurs && (
        <LimitsOfAccount
          account={account}
          team={id}
          limits={limits.own}
          mayAdd={mayLimit}
          isForAllTeams={isForAllTeams}
        />
      )}
      <ModelsOfAccount account={account} vendor={vendor} rate={Number(known.usd_inr_rate)} may={may} />
    </>
  );
}

function describeKey({ credential_env, has_credential }: ProviderAccount): string {
  if (credential_env) return `in the setting ${credential_env} of the installation`;
  return has_credential ? "kept encrypted" : "it needs none";
}

/** What is missing before somebody can use it. */
function NextStep({
  account,
  team,
  isOfThePlatform,
}: {
  account: ProviderAccount;
  team: string;
  isOfThePlatform: boolean;
}) {
  if (account.waiting_request) {
    return (
      <Notice>
        Somebody of the Platform team has to decide about it. Until then nobody can change it:{" "}
        <Link href={`/teams/${team}/change-requests`} prefetch={false} className="underline underline-offset-4">
          Change requests
        </Link>
        .
      </Notice>
    );
  }
  if (account.is_approved || !account.enabled || account.models.length === 0) return null;
  return (
    <Notice>
      {isOfThePlatform
        ? "The Platform team can try it now, under Models. Nobody else can, before a second person has approved it."
        : "Nobody can use it before somebody of the Platform team has approved it."}
    </Notice>
  );
}
