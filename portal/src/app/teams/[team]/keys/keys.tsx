import {
  changeKey,
  createKey,
  createOwnKey,
  createReportKey,
  renewKey,
  revokeKey,
} from "@/app/teams/[team]/keys/actions";
import { RoleChoice } from "@/app/teams/[team]/people/people";
import { Badge } from "@/components/badge";
import { Card } from "@/components/card";
import { FormDialog } from "@/components/dialog";
import { CheckBox, Choice, Field } from "@/components/field";
import { NothingHere } from "@/components/nothing-here";
import { Cell, Row, Table } from "@/components/table";
import type { Application, Key, KeyRules, RoleInUse } from "@/control-plane/schema";
import { count } from "@/words/numbers";
import { day, moment } from "@/words/times";

type Parts = {
  team: string;
  me: string;
  keys: Key[];
  applications: Application[]; // that a new key can be for
  roles: RoleInUse[];
  rules: KeyRules; // of the company
  mayManage: boolean;
  mayHaveOwn: boolean;
  mayHaveReports: boolean; // read by their own assistant
  isPlatform: boolean;
};

const LONGEST_REPORT_KEY = 30; // days, as the control plane has it

const USES = [
  { use: "models", label: "Ask models" },
  { use: "tools", label: "Use tools" },
  { use: "agents", label: "Start agents" },
  { use: "customer_passes", label: "Make passes for customers" },
];

export function Keys({
  team,
  me,
  keys,
  applications,
  roles,
  rules,
  mayManage,
  mayHaveOwn,
  mayHaveReports,
  isPlatform,
}: Parts) {
  return (
    <Card
      title="Keys"
      about="One key for each application and environment, so that each can be stopped alone."
      isFlush
      actions={
        <>
          {mayHaveReports && (
            <FormDialog
              open="New report key"
              title="New report key"
              about={`For your own assistant, such as Claude Code. With it you can ask what ${isPlatform ? "every team" : "this team"} spends and how long answers take. It only reads numbers, and never what somebody wrote.`}
              change={createReportKey.bind(null, team)}
              submit="Create"
              secretName="Your report key"
            >
              <Field label="Name" name="name" placeholder="My assistant" maxLength={100} required />
              <Field
                label="Days until it ends"
                name="days"
                type="number"
                min={1}
                max={Math.min(LONGEST_REPORT_KEY, rules.own_days)}
                defaultValue={Math.min(LONGEST_REPORT_KEY, rules.own_days)}
                required
              />
            </FormDialog>
          )}
          {mayHaveOwn && (
            <FormDialog
              open="New personal key"
              title="New personal key"
              about="For trying things out in your own code. It has the role that you have, at every moment."
              change={createOwnKey.bind(null, team)}
              submit="Create"
              secretName="Your key"
            >
              <Field label="Name" name="name" placeholder="My laptop" maxLength={100} required />
              <Field
                label="Days until it ends"
                name="days"
                type="number"
                min={1}
                max={rules.own_days}
                defaultValue={Math.min(30, rules.own_days)}
                required
              />
            </FormDialog>
          )}
          {mayManage && applications.length > 0 && (
            <NewKey team={team} applications={applications} roles={roles} rules={rules} />
          )}
        </>
      }
    >
      {keys.length === 0 ? (
        <NothingHere title="No key yet">With a key, an application asks models through the gateway.</NothingHere>
      ) : (
        <Table
          label="Keys"
          columns={[
            "Name",
            "For",
            "Role",
            { name: "A minute", isNumber: true },
            "State",
            { name: "Actions", isHidden: true },
          ]}
        >
          {keys.map((key) => (
            <Row key={key.id}>
              <Cell>
                <span className="font-medium">{key.name}</span>
                <code className="text-muted block font-mono text-xs">{key.prefix}…</code>
              </Cell>
              <Cell>
                {key.owner_kind === "person" ? (key.owner ?? "somebody who left") : key.application}
                <span className="text-muted block text-xs">
                  {key.owner_kind !== "person"
                    ? key.environment
                    : key.uses.includes("reports")
                      ? "only reports"
                      : "personal"}
                </span>
              </Cell>
              <Cell>{key.role ?? <span className="text-muted">that of the person</span>}</Cell>
              <Cell isNumber>{key.rpm_limit === null ? "no limit" : count(key.rpm_limit)}</Cell>
              <Cell>
                <State of={key} />
              </Cell>
              <Cell>
                {key.works && (mayManage || key.owner_id === me) && (
                  <Changes team={team} of={key} mayManage={mayManage} isOwn={key.owner_id === me} />
                )}
              </Cell>
            </Row>
          ))}
        </Table>
      )}
    </Card>
  );
}

type NewKeyParts = { team: string; applications: Application[]; roles: RoleInUse[]; rules: KeyRules };

function NewKey({ team, applications, roles, rules }: NewKeyParts) {
  return (
    <FormDialog
      open="New key"
      look="main"
      title="New key for an application"
      change={createKey.bind(null, team)}
      submit="Create"
      secretName="The key"
    >
      <Field label="Name" name="name" placeholder="Refund agent, live" maxLength={100} required />
      <div className="grid gap-4 sm:grid-cols-2">
        <Choice label="Application" name="application_id" hint="Cost and traces can be searched by it." required>
          {applications.map((one) => (
            <option key={one.id} value={one.id}>
              {one.name}
            </option>
          ))}
        </Choice>
        <Choice label="Environment" name="environment" defaultValue="development">
          <option value="development">Development</option>
          <option value="staging">Staging</option>
          <option value="production">Production</option>
        </Choice>
      </div>
      <RoleChoice roles={roles} hint="What the application may do. You can only give rights that you have yourself." />
      <fieldset className="grid gap-2">
        <legend className="mb-2 font-medium">What it is for</legend>
        {USES.map(({ use, label }) => (
          <CheckBox key={use} label={label} name="uses" value={use} defaultChecked={use === "models"} />
        ))}
      </fieldset>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Requests a minute" name="rpm_limit" inputMode="numeric" hint="Empty: no limit of its own." />
        <Field
          label="Days until it ends"
          name="days"
          inputMode="numeric"
          defaultValue={rules.application_days ?? ""}
          hint={
            rules.application_days ? `At most ${rules.application_days} days.` : "Empty: until somebody revokes it."
          }
        />
      </div>
    </FormDialog>
  );
}

function State({ of: key }: { of: Key }) {
  if (key.revoked_at) return <Badge tone="neutral">revoked on {day(key.revoked_at)}</Badge>;
  if (!key.works) return <Badge tone="warning">{whyNot(key)}</Badge>;
  return (
    <>
      <Badge tone="good">works</Badge>
      {key.expires_at && (
        <span className="text-muted block text-xs">
          until {key.is_renewed ? moment(key.expires_at) : day(key.expires_at)}
          {key.is_renewed && <span className="block">a new one is there</span>}
        </span>
      )}
    </>
  );
}

function whyNot(key: Key): string {
  if (key.expires_at !== null && new Date(key.expires_at) <= new Date()) return "ended";
  return key.application_id ? "application switched off" : "its person left";
}

function Changes({ team, of: key, mayManage, isOwn }: { team: string; of: Key; mayManage: boolean; isOwn: boolean }) {
  return (
    <div className="flex justify-end gap-1">
      {mayManage && (
        <FormDialog
          open="Change"
          of={key.name}
          isSmall
          title={`Change ${key.name}`}
          about="Everything else about a key stays as it is. For another role, make a new key."
          change={changeKey.bind(null, team, key.id)}
          submit="Save"
        >
          <Field label="Name" name="name" defaultValue={key.name} maxLength={100} required />
          <Field
            label="Requests a minute"
            name="rpm_limit"
            inputMode="numeric"
            defaultValue={key.rpm_limit ?? ""}
            hint="Empty: no limit of its own."
          />
        </FormDialog>
      )}
      {mayManage && key.application_id && !key.is_renewed && (
        <FormDialog
          open="Renew"
          of={key.name}
          isSmall
          title={`Renew ${key.name}?`}
          about="You get a new key that may do the same. The old one goes on for a while, so that nothing stops until the new one is in its place."
          change={renewKey.bind(null, team, key.id)}
          submit="Renew"
          secretName="The new key"
        >
          <Choice label="The old key works for" name="hours" defaultValue="24">
            <option value="1">1 more hour</option>
            <option value="24">1 more day</option>
            <option value="168">7 more days</option>
            <option value="0">not at all from now on</option>
          </Choice>
        </FormDialog>
      )}
      <FormDialog
        open="Revoke"
        of={key.name}
        isSmall
        look="danger"
        title={`Revoke ${key.name}?`}
        about="Whoever uses it gets an error within a second. There is no way back."
        change={revokeKey.bind(null, team, key.id, isOwn && !mayManage)}
        submit="Revoke"
        isDanger
      />
    </div>
  );
}
