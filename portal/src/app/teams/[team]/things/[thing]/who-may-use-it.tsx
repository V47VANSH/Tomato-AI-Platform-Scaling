import { giveAccess, switchAccess, takeAccessBack } from "@/app/teams/[team]/access/actions";
import { HowLong } from "@/app/teams/[team]/access/ask";
import { Badge } from "@/components/badge";
import { Card } from "@/components/card";
import { FormDialog } from "@/components/dialog";
import { CheckBox, Choice } from "@/components/field";
import { NothingHere } from "@/components/nothing-here";
import { SavedForm } from "@/components/saved-form";
import { Cell, Row, Table } from "@/components/table";
import type { AccessList, Application, Grant, Member, OtherTeam, RoleInUse, Thing } from "@/control-plane/schema";
import { receiverOf, until } from "@/words/things";

/** Whom one can choose. teams: null, if this thing is not ours to share. */
export type Choosable = {
  roles: RoleInUse[];
  people: Member[];
  applications: Application[];
  teams: OtherTeam[] | null;
};

type Parts = { team: string; list: AccessList; mayGive: boolean; choosable: Choosable | null };

const MAY = { use: "use it", manage: "use it, and decide who else may", approve: "approve what is done with it" };

export function WhoMayUseIt({ team, list, mayGive, choosable }: Parts) {
  const { thing, grants, is_kept_itself } = list;
  return (
    <>
      <Card
        title="Who may use it"
        about={inOneSentence(thing)}
        isFlush
        actions={choosable && <Give team={team} thing={thing} choosable={choosable} />}
      >
        {grants.length === 0 ? (
          <NothingHere title="Nobody was chosen">
            {thing.is_ours && !thing.is_kept ? "It is for this team only." : "Give it to somebody to change that."}
          </NothingHere>
        ) : (
          <Table label="Access" columns={["Who", "May", "Given by", "Until", { name: "Actions", isHidden: true }]}>
            {grants.map((grant) => (
              <Row key={grant.id}>
                <Cell>
                  <span className="font-medium">{receiverOf(grant)}</span>
                  {grant.is_for_box && <span className="text-muted block text-xs">with everything in {thing.box}</span>}
                </Cell>
                <Cell>{MAY[grant.may]}</Cell>
                <Cell>{grant.given_by ?? (grant.is_from_owner ? thing.owner : "somebody who left")}</Cell>
                <Cell>{grant.is_over ? <Badge tone="warning">ended</Badge> : until(grant.ends_at)}</Cell>
                <Cell>
                  {mayGive && grant.is_ours && !grant.is_for_box && (
                    <TakeBack team={team} thing={thing} grant={grant} />
                  )}
                </Cell>
              </Row>
            ))}
          </Table>
        )}
      </Card>
      <Card title="How open it is">
        <SavedForm change={switchAccess.bind(null, team, thing.id)} submit="Save" mayEdit={mayGive}>
          <CheckBox
            label="In this team, only for those whom we choose"
            name="is_kept"
            defaultChecked={is_kept_itself}
            hint="Without it, everybody in this team may use it. With it, only the people, roles and applications of this team on the list."
          />
          {thing.is_ours && (
            <CheckBox
              label="Other teams may see that it exists, and ask for it"
              name="is_listed"
              defaultChecked={thing.is_listed}
              hint="They see its name and that it belongs to this team. They cannot use it until somebody gives it to them."
            />
          )}
        </SavedForm>
      </Card>
    </>
  );
}

function inOneSentence(thing: Thing): string {
  if (!thing.has_team)
    return "This team as a whole does not have it. Its owner can give it to the team or to some of you.";
  if (thing.is_kept) return "In this team, only those may use it whom somebody chose.";
  return "Everybody in this team may use it.";
}

function Give({ team, thing, choosable }: { team: string; thing: Thing; choosable: Choosable }) {
  const { roles, people, applications, teams } = choosable;
  return (
    <FormDialog
      open="Give access"
      look="main"
      title={`Give access to ${thing.name}`}
      about={
        thing.is_kept
          ? "It counts within a second."
          : "Everybody in this team has it already. A choice among your own people counts when it is only for those whom you choose."
      }
      change={giveAccess.bind(null, team, thing.id)}
      submit="Give"
    >
      <Choice label="To whom" name="to" required>
        {teams && <option value="everyone">Everyone, in all teams</option>}
        <Group label="Roles in this team" kind="role" options={roles} />
        <Group label="People in this team" kind="person" options={people} />
        <Group label="Applications of this team" kind="application" options={applications} />
        {teams && <Group label="Other teams" kind="team" options={teams} />}
      </Choice>
      <div className="grid gap-4 sm:grid-cols-2">
        <Choice label="They may" name="may" hint="Only people and roles of this team can decide about others.">
          <option value="use">{MAY.use}</option>
          <option value="manage">{MAY.manage}</option>
        </Choice>
        <HowLong />
      </div>
    </FormDialog>
  );
}

type Option = { id: string; name: string };

/** The kind is part of the value, because one list offers all of them. */
function Group({ label, kind, options }: { label: string; kind: Grant["to_kind"]; options: Option[] }) {
  if (options.length === 0) return null;
  return (
    <optgroup label={label}>
      {options.map(({ id, name }) => (
        <option key={id} value={`${kind} ${id}`}>
          {name}
        </option>
      ))}
    </optgroup>
  );
}

function TakeBack({ team, thing, grant }: { team: string; thing: Thing; grant: Grant }) {
  const who = receiverOf(grant);
  return (
    <div className="flex justify-end">
      <FormDialog
        open="Take back"
        of={who}
        look="danger"
        isSmall
        title={`Take ${thing.name} back from ${who}?`}
        about="Their next request for it is refused, unless they have it in another way."
        change={takeAccessBack.bind(null, team, thing.id, grant.id)}
        submit="Take back"
        isDanger
      />
    </div>
  );
}
