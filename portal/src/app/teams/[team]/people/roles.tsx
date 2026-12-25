import { Badge } from "@/components/badge";
import { Card } from "@/components/card";
import { FormDialog } from "@/components/dialog";
import { CheckBox, Field } from "@/components/field";
import type { Change } from "@/components/form";
import { NothingHere } from "@/components/nothing-here";
import { Cell, Row, Table } from "@/components/table";
import type { Outcome } from "@/control-plane/answers";
import type { PermissionMeaning, RoleInUse } from "@/control-plane/schema";

type Parts = {
  title: string;
  about: string;
  roles: RoleInUse[];
  meanings: PermissionMeaning[];
  mayManage: boolean;
  save: (role: string | null, before: Outcome, form: FormData) => Promise<Outcome>;
  remove: (role: string) => Promise<Outcome>;
  isOfThePlatform?: boolean; // these roles belong to all teams, and are changed here
};

export function Roles({ title, about, roles, meanings, mayManage, save, remove, isOfThePlatform = false }: Parts) {
  const isOurs = (role: RoleInUse) => !role.is_default && role.is_shared === isOfThePlatform;
  return (
    <Card
      title={title}
      about={about}
      isFlush
      actions={
        mayManage && <RoleDialog open="New role" title="New role" change={save.bind(null, null)} meanings={meanings} />
      }
    >
      {roles.length === 0 ? (
        <NothingHere title="No such role yet" />
      ) : (
        <Table
          label={title}
          columns={[
            "Name",
            "Rights",
            { name: "People", isNumber: true },
            { name: "Keys", isNumber: true },
            { name: "Actions", isHidden: true },
          ]}
        >
          {roles.map((role) => (
            <Row key={role.id}>
              <Cell>
                <span className="font-medium">{role.name}</span>{" "}
                {role.is_default ? (
                  <Badge>default</Badge>
                ) : (
                  role.is_shared && !isOfThePlatform && <Badge>for all teams</Badge>
                )}
              </Cell>
              <Cell isWide>
                <RightsList role={role} meanings={meanings} />
              </Cell>
              <Cell isNumber>{role.people}</Cell>
              <Cell isNumber>{role.keys}</Cell>
              <Cell>
                {mayManage && isOurs(role) && (
                  <div className="flex justify-end gap-1">
                    <RoleDialog
                      open="Change"
                      title={`Change ${role.name}`}
                      change={save.bind(null, role.id)}
                      meanings={meanings}
                      role={role}
                    />
                    <FormDialog
                      open="Remove"
                      of={role.name}
                      isSmall
                      look="danger"
                      title={`Remove the role ${role.name}?`}
                      change={remove.bind(null, role.id)}
                      submit="Remove"
                      isDanger
                    />
                  </div>
                )}
              </Cell>
            </Row>
          ))}
        </Table>
      )}
    </Card>
  );
}

function RightsList({ role, meanings }: { role: RoleInUse; meanings: PermissionMeaning[] }) {
  const given = meanings.filter((one) => role.permissions.includes(one.name));
  return (
    <details>
      <summary className="w-fit rounded whitespace-nowrap">
        {given.length} of {meanings.length}
      </summary>
      <ul className="text-muted mt-1.5 grid list-disc gap-0.5 pl-4 text-xs">
        {given.map((one) => (
          <li key={one.name}>{one.meaning}</li>
        ))}
      </ul>
    </details>
  );
}

type DialogParts = { open: string; title: string; change: Change; meanings: PermissionMeaning[]; role?: RoleInUse };

function RoleDialog({ open, title, change, meanings, role }: DialogParts) {
  return (
    <FormDialog
      open={open}
      of={role?.name}
      look={role ? "plain" : "main"}
      isSmall={!!role}
      title={title}
      about="You can only give rights that you have yourself."
      change={change}
      submit="Save"
    >
      <Field label="Name" name="name" defaultValue={role?.name} maxLength={100} required />
      <fieldset className="grid gap-2">
        <legend className="mb-2 font-medium">Rights</legend>
        {meanings.map((one) => (
          <CheckBox
            key={one.name}
            label={one.meaning}
            name="permissions"
            value={one.name}
            defaultChecked={role?.permissions.includes(one.name)}
          />
        ))}
      </fieldset>
    </FormDialog>
  );
}
