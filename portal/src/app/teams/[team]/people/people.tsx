import { addPerson, giveRole, removePerson } from "@/app/teams/[team]/people/actions";
import { Badge } from "@/components/badge";
import { Card } from "@/components/card";
import { FormDialog } from "@/components/dialog";
import { Choice, Field } from "@/components/field";
import { NothingHere } from "@/components/nothing-here";
import { Cell, Row, Table } from "@/components/table";
import type { Member, RoleInUse } from "@/control-plane/schema";
import { day } from "@/words/times";

type Parts = { team: string; me: string; people: Member[]; roles: RoleInUse[]; mayManage: boolean };

export function People({ team, me, people, roles, mayManage }: Parts) {
  return (
    <Card
      title="People"
      isFlush
      actions={
        mayManage && (
          <FormDialog
            open="Add a person"
            look="main"
            title="Add a person"
            about="They need an account first. A platform admin creates it."
            change={addPerson.bind(null, team)}
            submit="Add"
          >
            <Field label="Email" name="email" type="email" required />
            <RoleChoice roles={roles} />
          </FormDialog>
        )
      }
    >
      {people.length === 0 ? (
        <NothingHere title="Nobody is in this team yet">The Platform team can give it an admin.</NothingHere>
      ) : (
        <Table
          label="People"
          columns={["Name", "Role", "Since", ...(mayManage ? [{ name: "Actions", isHidden: true }] : [])]}
        >
          {people.map((person) => (
            <Row key={person.id}>
              <Cell>
                <span className="font-medium">{person.name}</span> {person.id === me && <Badge>you</Badge>}{" "}
                {person.is_disabled && <Badge tone="warning">account disabled</Badge>}
                <span className="text-muted block text-xs">{person.email}</span>
              </Cell>
              <Cell>{person.role}</Cell>
              <Cell>{day(person.since)}</Cell>
              {mayManage && (
                <Cell>
                  <div className="flex justify-end gap-1">
                    <FormDialog
                      open="Change role"
                      of={person.name}
                      isSmall
                      title={`The role of ${person.name}`}
                      change={giveRole.bind(null, team, person.id)}
                      submit="Save"
                    >
                      <RoleChoice roles={roles} chosen={person.role_id} />
                    </FormDialog>
                    <FormDialog
                      open="Remove"
                      of={person.name}
                      isSmall
                      look="danger"
                      title={`Remove ${person.name} from the team?`}
                      about="They lose this team at their next click, and their personal keys stop within a second. Their account stays."
                      change={removePerson.bind(null, team, person.id)}
                      submit="Remove"
                      isDanger
                    />
                  </div>
                </Cell>
              )}
            </Row>
          ))}
        </Table>
      )}
    </Card>
  );
}

export function RoleChoice({ roles, chosen, hint }: { roles: RoleInUse[]; chosen?: string; hint?: string }) {
  return (
    <Choice label="Role" name="role_id" defaultValue={chosen} hint={hint} required>
      {roles.map((role) => (
        <option key={role.id} value={role.id}>
          {role.name}
        </option>
      ))}
    </Choice>
  );
}
