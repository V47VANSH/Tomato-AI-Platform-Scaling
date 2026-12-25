import { addChannel, removeChannel, testChannel } from "@/app/teams/[team]/budgets/actions";
import { Badge } from "@/components/badge";
import { Card } from "@/components/card";
import { FormDialog } from "@/components/dialog";
import { Choice, Field } from "@/components/field";
import { NothingHere } from "@/components/nothing-here";
import { Cell, Row, Table } from "@/components/table";
import type { Alert, AlertChannel } from "@/control-plane/schema";
import { describeAlert, describeUse, PERIODS } from "@/words/limits";
import { ago, moment } from "@/words/times";

export function Alerts({ alerts }: { alerts: Alert[] }) {
  return (
    <Card title="Alerts" about="At 75, 90, 95 and 100% of each budget and limit, once for each." isFlush>
      {alerts.length === 0 ? (
        <NothingHere title="No alert yet" />
      ) : (
        <Table label="Alerts" columns={["What", "Used", "In", "When"]}>
          {alerts.map((alert) => (
            <Row key={alert.id}>
              <Cell isWide>{describeAlert(alert)}</Cell>
              <Cell>
                <Badge tone={alert.percent >= 100 ? "bad" : "warning"}>{alert.percent}%</Badge> {describeUse(alert)}
              </Cell>
              <Cell>{PERIODS[alert.period as keyof typeof PERIODS] ?? alert.period}</Cell>
              <Cell>
                <time dateTime={alert.created_at} title={moment(alert.created_at)}>
                  {ago(alert.created_at)}
                </time>
              </Cell>
            </Row>
          ))}
        </Table>
      )}
    </Card>
  );
}

const KINDS: Record<AlertChannel["kind"], string> = { slack: "Slack", webhook: "Own program" };

type Parts = { team: string; channels: AlertChannel[]; mayEdit: boolean };

export function Channels({ team, channels, mayEdit }: Parts) {
  const columns = [
    "Name",
    "Kind",
    "Leads to",
    "Last message",
    ...(mayEdit ? [{ name: "Actions", isHidden: true }] : []),
  ];
  return (
    <Card
      title="Where alerts are sent"
      about="They always stand here too."
      isFlush
      actions={mayEdit && <NewChannel team={team} />}
    >
      {channels.length === 0 ? (
        <NothingHere title="Nowhere yet">Add the chat room of your team, so that nobody has to look here.</NothingHere>
      ) : (
        <Table label="Where alerts are sent" columns={columns}>
          {channels.map((channel) => (
            <Row key={channel.id}>
              <Cell>{channel.name}</Cell>
              <Cell>{KINDS[channel.kind]}</Cell>
              <Cell>{channel.host}</Cell>
              <Cell isWide>
                {channel.last_problem ? (
                  <Badge tone="bad">{channel.last_problem}</Badge>
                ) : channel.last_sent_at ? (
                  ago(channel.last_sent_at)
                ) : (
                  "none yet"
                )}
              </Cell>
              {mayEdit && (
                <Cell>
                  <div className="flex justify-end gap-1">
                    <FormDialog
                      open="Try"
                      of={channel.name}
                      isSmall
                      title={`Send a test to ${channel.name}?`}
                      about="One message that says that it is a test."
                      change={testChannel.bind(null, team, channel.id)}
                      submit="Send"
                    />
                    <FormDialog
                      open="Remove"
                      of={channel.name}
                      isSmall
                      look="danger"
                      title={`Remove ${channel.name}?`}
                      about="No alert is sent there any more."
                      change={removeChannel.bind(null, team, channel.id)}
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

function NewChannel({ team }: { team: string }) {
  return (
    <FormDialog
      open="Add a channel"
      title="Add a channel"
      about="We send short messages there, never the text of a request."
      change={addChannel.bind(null, team)}
      submit="Add"
    >
      <Field label="Name" name="name" maxLength={100} placeholder="On call" required />
      <Choice label="Kind" name="kind" hint="A program gets the numbers as JSON too.">
        {Object.entries(KINDS).map(([kind, name]) => (
          <option key={kind} value={kind}>
            {name}
          </option>
        ))}
      </Choice>
      <Field
        label="Address"
        name="address"
        type="password"
        autoComplete="off"
        placeholder="https://hooks.slack.com/services/…"
        hint="In Slack: “Incoming Webhooks”. Whoever knows it can write into the room, so nobody can read it here again."
        required
      />
    </FormDialog>
  );
}
