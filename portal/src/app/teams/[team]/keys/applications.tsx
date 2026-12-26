import { changeApplication, createApplication, setNetworks } from "@/app/teams/[team]/keys/actions";
import { Badge } from "@/components/badge";
import { Card } from "@/components/card";
import { FormDialog } from "@/components/dialog";
import { CheckBox, Choice, Field, TextArea } from "@/components/field";
import { NothingHere } from "@/components/nothing-here";
import { Cell, Row, Table } from "@/components/table";
import type { Application, Member } from "@/control-plane/schema";
import { DATA_LEVELS } from "@/words/providers";

type Parts = { team: string; applications: Application[]; people: Member[]; mayManage: boolean };

export function Applications({ team, applications, people, mayManage }: Parts) {
  return (
    <Card
      title="Applications"
      about="Somebody answers for each one. Switching it off stops all its keys together."
      isFlush
      actions={
        mayManage && (
          <FormDialog
            open="New application"
            look="main"
            title="New application"
            change={createApplication.bind(null, team)}
            submit="Create"
          >
            <Field
              label="Name"
              name="name"
              placeholder="refund-agent"
              pattern="[a-z0-9]+(-[a-z0-9]+)*"
              title="Small letters, digits and single dashes, like refund-agent"
              maxLength={60}
              hint="It never changes, because costs and traces are found by it."
              required
            />
            <About people={people} />
          </FormDialog>
        )
      }
    >
      {applications.length === 0 ? (
        <NothingHere title="No application yet">
          Make one for each program that asks models. Then give it a key.
        </NothingHere>
      ) : (
        <Table
          label="Applications"
          columns={[
            "Name",
            "Who answers for it",
            { name: "Working keys", isNumber: true },
            "State",
            ...(mayManage ? [{ name: "Actions", isHidden: true }] : []),
          ]}
        >
          {applications.map((one) => (
            <Row key={one.id}>
              <Cell isWide>
                <code className="font-medium">{one.name}</code>
                <span className="text-muted block text-xs">{one.description}</span>
              </Cell>
              <Cell>{one.owner ?? <Badge tone="warning">nobody</Badge>}</Cell>
              <Cell isNumber>{one.is_disabled ? 0 : one.keys}</Cell>
              <Cell>
                {one.is_disabled ? <Badge tone="warning">switched off</Badge> : <Badge tone="good">works</Badge>}{" "}
                {one.is_limited && <Badge tone="info">only what was chosen</Badge>}{" "}
                {one.data_level && <Badge>{DATA_LEVELS[one.data_level].name} data</Badge>}{" "}
                {one.networks.length > 0 && <Badge tone="info">only from {one.networks.join(", ")}</Badge>}
              </Cell>
              {mayManage && (
                <Cell>
                  <div className="flex justify-end gap-1">
                    <FormDialog
                      open="Networks"
                      of={one.name}
                      isSmall
                      title={`From where may ${one.name} ask?`}
                      about="Its keys work only from these networks. A stolen key is then of no use anywhere else. Within a second it counts for all its keys."
                      change={setNetworks.bind(null, team, one.id)}
                      submit="Save"
                    >
                      <TextArea
                        label="Networks"
                        name="networks"
                        rows={4}
                        defaultValue={one.networks.join("\n")}
                        placeholder={"203.0.113.0/24\n198.51.100.7"}
                        hint="One in each line. Empty: from everywhere."
                      />
                    </FormDialog>
                    <FormDialog
                      open="Change"
                      of={one.name}
                      isSmall
                      title={`Change ${one.name}`}
                      change={changeApplication.bind(null, team, one.id)}
                      submit="Save"
                    >
                      <About people={people} application={one} />
                      <Choice
                        label="Its requests are at least"
                        name="data_level"
                        defaultValue={one.data_level ?? ""}
                        hint="Only models that may get such data are asked. A caller can say that a request is more sensitive, but not that it is less."
                      >
                        <option value="">As the caller says, and otherwise internal</option>
                        {Object.entries(DATA_LEVELS).map(([level, { about }]) => (
                          <option key={level} value={level}>
                            {about}
                          </option>
                        ))}
                      </Choice>
                      <CheckBox
                        label="Only what was chosen for it"
                        name="is_limited"
                        defaultChecked={one.is_limited}
                        hint="It may use nothing except the models and virtual models that were given to it by name."
                      />
                      <CheckBox
                        label="Switched off"
                        name="is_disabled"
                        defaultChecked={one.is_disabled}
                        hint="None of its keys works any more, within a second. Switched on again, they work as before."
                      />
                    </FormDialog>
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

function About({ people, application }: { people: Member[]; application?: Application }) {
  return (
    <>
      <TextArea
        label="What it does"
        name="description"
        rows={2}
        maxLength={500}
        defaultValue={application?.description}
        placeholder="Decides about refunds in the support chat"
      />
      <Choice
        label="Who answers for it"
        name="owner_id"
        defaultValue={application?.owner_id ?? ""}
        hint="Whom to ask when it costs too much or does something wrong."
      >
        <option value="">Nobody yet</option>
        {people.map((person) => (
          <option key={person.id} value={person.id}>
            {person.name}
          </option>
        ))}
      </Choice>
    </>
  );
}
