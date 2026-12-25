import { Badge } from "@/components/badge";
import type { ProviderAccount } from "@/control-plane/schema";

export function AccountState({ account }: { account: ProviderAccount }) {
  return (
    <span className="inline-flex flex-wrap gap-1">
      <OneWord account={account} />
      {account.is_test && <Badge>only for teams of tests</Badge>}
    </span>
  );
}

function OneWord({ account }: { account: ProviderAccount }) {
  const { is_approved, enabled, waiting_request, models } = account;
  if (waiting_request) return <Badge tone="info">waits for approval</Badge>;
  if (!is_approved) return enabled ? <Badge>not approved yet</Badge> : <Badge tone="bad">refused</Badge>;
  if (!enabled) return <Badge tone="warning">switched off</Badge>;
  if (models.some((model) => !model.is_approved)) return <Badge tone="info">has models without approval</Badge>;
  return <Badge tone="good">on</Badge>;
}
