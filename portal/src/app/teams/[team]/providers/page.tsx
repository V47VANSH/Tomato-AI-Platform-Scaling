import type { Metadata } from "next";
import Link from "next/link";

import type { TeamPage } from "@/app/teams/[team]/layout";
import { AccountState } from "@/app/teams/[team]/providers/account-state";
import { ButtonLink } from "@/components/button";
import { Card } from "@/components/card";
import { NothingHere } from "@/components/nothing-here";
import { PageHead } from "@/components/page-head";
import { Cell, Row, Table } from "@/components/table";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, readPlatformRights, Rights } from "@/control-plane/frame";
import type { KnownProviders, ProviderAccount } from "@/control-plane/schema";
import { DATA_LEVELS } from "@/words/providers";

export const metadata: Metadata = { title: "Provider accounts" };

export default async function ProvidersPage({ params }: TeamPage) {
  const { team: id } = await params;
  const api = await controlPlane();
  const path = { params: { path: { team_id: id } } };
  const [{ team, permissions }, platform, ours, known] = await Promise.all([
    readFrame(id),
    readPlatformRights(),
    look(api.GET("/api/teams/{team_id}/provider-accounts", path)),
    look(api.GET("/api/teams/{team_id}/known-providers", path)),
  ]);
  const seesAll = team.is_platform && platform.has("platform.settings.read");
  const all = seesAll ? await look(api.GET("/api/platform/provider-accounts")) : [];
  const others = all.filter((account) => account.team_id !== id);
  return (
    <>
      <PageHead
        title="Provider accounts"
        about="An address, a key, and the models behind them. Somebody of the Platform team approves each account. Then it can be given to other teams."
        actions={
          new Rights(permissions).has("accounts.prepare") && (
            <ButtonLink href={`/teams/${id}/providers/new`} look="main">
              New account
            </ButtonLink>
          )
        }
      />
      <Card title={`Accounts of ${team.name}`} isFlush>
        {ours.length === 0 ? (
          <NothingHere title="This team has no account of its own">
            What other teams have given to it is under{" "}
            <Link href={`/teams/${id}/models`} prefetch={false} className="text-ink underline underline-offset-4">
              Models
            </Link>
            .
          </NothingHere>
        ) : (
          <Accounts label={`Accounts of ${team.name}`} accounts={ours} known={known} team={id} />
        )}
      </Card>
      {others.length > 0 && (
        <Card title="Accounts of other teams" isFlush>
          <Accounts label="Accounts of other teams" accounts={others} known={known} team={id} hasOwners />
        </Card>
      )}
    </>
  );
}

type Parts = { label: string; accounts: ProviderAccount[]; known: KnownProviders; team: string; hasOwners?: boolean };

function Accounts({ label, accounts, known, team, hasOwners = false }: Parts) {
  return (
    <Table
      label={label}
      columns={[
        "Name",
        ...(hasOwners ? ["Team"] : []),
        "Provider",
        "State",
        { name: "Models", isNumber: true },
        "Data up to",
      ]}
    >
      {accounts.map((account) => (
        <Row key={account.id}>
          <Cell>
            <Link
              href={`/teams/${team}/providers/${account.id}`}
              prefetch={false}
              className="font-mono font-medium underline-offset-4 hover:underline"
            >
              {account.name}
            </Link>
          </Cell>
          {hasOwners && <Cell>{account.team}</Cell>}
          <Cell isWide>
            {known.vendors.find((vendor) => vendor.id === account.vendor)?.name ?? "A server of our own"}
            <span className="text-muted block text-xs break-all">{account.base_url}</span>
          </Cell>
          <Cell>
            <AccountState account={account} />
          </Cell>
          <Cell isNumber>{account.models.length}</Cell>
          <Cell>{DATA_LEVELS[account.data_level].name}</Cell>
        </Row>
      ))}
    </Table>
  );
}
