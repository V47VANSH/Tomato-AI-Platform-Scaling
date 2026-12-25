import Link from "next/link";

import { removeGroup, saveGroup } from "@/app/teams/[team]/guardrails/actions";
import { type Askable, CheckFields } from "@/app/teams/[team]/guardrails/check-fields";
import { Badge } from "@/components/badge";
import { Card } from "@/components/card";
import { FormDialog } from "@/components/dialog";
import { Field } from "@/components/field";
import { NothingHere } from "@/components/nothing-here";
import { Cell, Row, Table } from "@/components/table";
import type { GuardrailGroup } from "@/control-plane/schema";
import { describeCheck, describeKinds } from "@/words/checks";

type Parts = { team: string; groups: GuardrailGroup[]; askable: Askable[]; mayEdit: boolean };

/** What can be checked. A group does nothing until a policy uses it. */
export function Groups({ team, groups, askable, mayEdit }: Parts) {
  const columns = ["Name", "Checks", "Policies", ...(mayEdit ? [{ name: "Actions", isHidden: true }] : [])];
  return (
    <Card
      title="Guardrail groups"
      about="Checks that belong together. A group does nothing by itself: a policy says when it runs."
      isFlush
      actions={mayEdit && <GroupDialog team={team} askable={askable} />}
    >
      {groups.length === 0 ? (
        <NothingHere title="No group yet">Make one for keys and passwords first. It is the most useful.</NothingHere>
      ) : (
        <Table label="Guardrail groups" columns={columns}>
          {groups.map((group) => (
            <Row key={group.id}>
              <Cell>
                <Link
                  href={`/teams/${team}/things/${group.id}`}
                  prefetch={false}
                  className="font-mono font-medium underline-offset-4 hover:underline"
                >
                  {group.name}
                </Link>{" "}
                {group.owner && <Badge>from {group.owner}</Badge>}{" "}
                {!group.has_team && <Badge tone="warning">not for your team yet</Badge>}
                {group.description && <span className="text-muted block text-xs">{group.description}</span>}
              </Cell>
              <Cell isWide>{group.checks?.map(describeCheck).join("; ") ?? describeKinds(group.kinds)}</Cell>
              <Cell isNumber>{group.used_by}</Cell>
              {mayEdit && (
                <Cell>
                  {!group.owner && (
                    <div className="flex justify-end gap-1">
                      <GroupDialog team={team} askable={askable} group={group} />
                      <FormDialog
                        open="Remove"
                        of={group.name}
                        isSmall
                        look="danger"
                        title={`Remove the group ${group.name}?`}
                        about="This only works if no policy uses it."
                        change={removeGroup.bind(null, team, group.id)}
                        submit="Remove"
                        isDanger
                      />
                    </div>
                  )}
                </Cell>
              )}
            </Row>
          ))}
        </Table>
      )}
    </Card>
  );
}

function GroupDialog({ team, askable, group }: { team: string; askable: Askable[]; group?: GuardrailGroup }) {
  return (
    <FormDialog
      open={group ? "Change" : "New group"}
      of={group?.name}
      look={group ? "plain" : "main"}
      isSmall={!!group}
      title={group ? `Change ${group.name}` : "New group of checks"}
      about={group && group.used_by > 0 && "The policies that use it follow at once."}
      change={saveGroup.bind(null, team, group?.id ?? null)}
      submit="Save"
    >
      <Field
        label="Name"
        name="name"
        defaultValue={group?.name}
        maxLength={60}
        pattern="[a-z0-9]+(-[a-z0-9]+)*"
        title="Small letters and numbers, with - between them, like no-secrets"
        placeholder="no-secrets"
        required
      />
      <Field label="What it is for" name="description" defaultValue={group?.description} maxLength={500} />
      <CheckFields checks={group?.checks ?? []} askable={askable} />
    </FormDialog>
  );
}
