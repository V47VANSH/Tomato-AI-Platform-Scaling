import { createAccount, disableAccount, enableAccount, giveNewPassword } from "@/app/teams/[team]/people/actions";
import { Badge } from "@/components/badge";
import { Card } from "@/components/card";
import { FormDialog } from "@/components/dialog";
import { Field } from "@/components/field";
import { Cell, Row, Table } from "@/components/table";
import type { Account } from "@/control-plane/schema";

/** Everybody who can sign in, in whichever team. Only for the Platform team. */
export function Accounts({ accounts, me, mayManage }: { accounts: Account[]; me: string; mayManage: boolean }) {
  return (
    <Card
      title="Accounts"
      about="Everybody who can sign in. An account alone allows nothing: a team has to add the person."
      isFlush
      actions={
        mayManage && (
          <FormDialog
            open="New account"
            look="main"
            title="New account"
            about="You get a temporary password for them. They have to choose their own when they sign in for the first time."
            change={createAccount}
            submit="Create"
            secretName="Temporary password"
          >
            <Field label="Name" name="name" maxLength={100} required />
            <Field label="Work email" name="email" type="email" required />
          </FormDialog>
        )
      }
    >
      <Table label="Accounts" columns={["Name", "Teams", "State", { name: "Actions", isHidden: true }]}>
        {accounts.map((account) => (
          <Row key={account.id}>
            <Cell>
              <span className="font-medium">{account.name}</span> {account.id === me && <Badge>you</Badge>}
              <span className="text-muted block text-xs">{account.email}</span>
            </Cell>
            <Cell isWide>{account.teams.join(", ") || <span className="text-muted">none</span>}</Cell>
            <Cell>
              <State account={account} />
            </Cell>
            <Cell>{mayManage && account.id !== me && <Changes account={account} />}</Cell>
          </Row>
        ))}
      </Table>
    </Card>
  );
}

function State({ account }: { account: Account }) {
  if (account.is_disabled) return <Badge tone="warning">disabled</Badge>;
  if (account.must_change_password) return <Badge tone="info">temporary password</Badge>;
  return <Badge tone="good">can sign in</Badge>;
}

function Changes({ account }: { account: Account }) {
  if (account.is_disabled) {
    return (
      <div className="flex justify-end">
        <FormDialog
          open="Enable"
          of={account.name}
          isSmall
          title={`Enable the account of ${account.name}?`}
          about="They can sign in again and are in the same teams as before."
          change={enableAccount.bind(null, account.id)}
          submit="Enable"
        />
      </div>
    );
  }
  return (
    <div className="flex justify-end gap-1">
      <FormDialog
        open="New password"
        of={account.name}
        isSmall
        title={`A new password for ${account.name}?`}
        about="The old one stops working. They have to choose their own when they sign in."
        change={giveNewPassword.bind(null, account.id)}
        submit="Make one"
        secretName="Temporary password"
      />
      <FormDialog
        open="Disable"
        of={account.name}
        isSmall
        look="danger"
        title={`Disable the account of ${account.name}?`}
        about="They are out at their next click, in all teams, and their personal keys stop within a second."
        change={disableAccount.bind(null, account.id)}
        submit="Disable"
        isDanger
      />
    </div>
  );
}
