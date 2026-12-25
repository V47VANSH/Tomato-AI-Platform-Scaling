import { addSchedule, changeSchedule, removeSchedule } from "@/app/teams/[team]/agents/actions";
import { ScheduleFields } from "@/app/teams/[team]/agents/fields";
import { Badge } from "@/components/badge";
import { Card } from "@/components/card";
import { FormDialog } from "@/components/dialog";
import { NothingHere } from "@/components/nothing-here";
import { Cell, Row, Table } from "@/components/table";
import type { AgentSchedule } from "@/control-plane/schema";
import { whenOf } from "@/words/agents";
import { moment } from "@/words/times";

type Parts = {
  path: { team_id: string; agent_id: string };
  schedules: AgentSchedule[];
  isLive: boolean;
  mayEdit: boolean;
};

export function Timetable({ path, schedules, isLive, mayEdit }: Parts) {
  return (
    <Card
      title="Timetable"
      about="When it runs by itself. Then it works for nobody in particular, and may do what its own role allows."
      isFlush
      actions={
        mayEdit && (
          <FormDialog open="Add a time" title="Add a time" change={addSchedule.bind(null, path)} submit="Add">
            <ScheduleFields />
          </FormDialog>
        )
      }
    >
      {schedules.length === 0 ? (
        <NothingHere title="It only runs when somebody asks" />
      ) : (
        <Table label="Timetable" columns={["Name", "When", "Next time", { name: "Actions", isHidden: true }]}>
          {schedules.map((one) => (
            <Row key={one.id}>
              <Cell isWide>
                <span className="font-medium">{one.name}</span>
                <span className="text-muted line-clamp-2 block text-xs">{one.question}</span>
              </Cell>
              <Cell>{whenOf(one)}</Cell>
              <Cell>
                {!one.enabled ? (
                  <Badge tone="warning">switched off</Badge>
                ) : isLive ? (
                  moment(one.next_at)
                ) : (
                  <Badge>when a version is live</Badge>
                )}
              </Cell>
              <Cell>
                {mayEdit && (
                  <div className="flex justify-end gap-1">
                    <FormDialog
                      open="Change"
                      of={one.name}
                      isSmall
                      title={`Change ${one.name}`}
                      change={changeSchedule.bind(null, { ...path, schedule_id: one.id })}
                      submit="Save"
                    >
                      <ScheduleFields schedule={one} />
                    </FormDialog>
                    <FormDialog
                      open="Remove"
                      of={one.name}
                      look="danger"
                      isSmall
                      title={`Remove ${one.name}?`}
                      about="It does not run at this time any more. What it did stays."
                      change={removeSchedule.bind(null, { ...path, schedule_id: one.id })}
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
