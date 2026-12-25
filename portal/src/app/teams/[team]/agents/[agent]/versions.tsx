import { makeLive } from "@/app/teams/[team]/agents/actions";
import { Badge } from "@/components/badge";
import { ButtonLink } from "@/components/button";
import { Card } from "@/components/card";
import { FormDialog } from "@/components/dialog";
import { NothingHere } from "@/components/nothing-here";
import { Cell, Row, Table } from "@/components/table";
import type { AgentInside } from "@/control-plane/schema";
import { count } from "@/words/numbers";
import { ago } from "@/words/times";

type Parts = {
  path: { team_id: string; agent_id: string };
  inside: AgentInside;
  mayEdit: boolean;
  mayPublish: boolean;
};

export function Versions({ path, inside, mayEdit, mayPublish }: Parts) {
  const here = `/teams/${path.team_id}/agents/${path.agent_id}`;
  return (
    <Card
      title="Versions"
      about="A version never changes. One of them is live, and you can go back to an older one."
      isFlush
      actions={
        mayEdit && (
          <ButtonLink look="main" href={`${here}/build`}>
            New version
          </ButtonLink>
        )
      }
    >
      {inside.versions.length === 0 ? (
        <NothingHere title="No version yet">Write what it should do, and try it before others can use it.</NothingHere>
      ) : (
        <Table
          label="Versions"
          columns={[
            "Version",
            "What is new",
            "Model",
            { name: "Can use", isNumber: true },
            "Made",
            { name: "Actions", isHidden: true },
          ]}
        >
          {inside.versions.map((version) => {
            const isLive = version.id === inside.live_version_id;
            return (
              <Row key={version.id}>
                <Cell>
                  {version.number} {isLive && <Badge tone="good">live</Badge>}
                </Cell>
                <Cell isWide>{version.note || <span className="text-muted">nothing written</span>}</Cell>
                <Cell>
                  <code>{version.model}</code>
                </Cell>
                <Cell isNumber>{count(version.things.length)}</Cell>
                <Cell>
                  {ago(version.created_at)}, {version.made_by ?? "somebody who left"}
                </Cell>
                <Cell>
                  <div className="flex justify-end gap-1">
                    {mayEdit && (
                      <>
                        <ButtonLink
                          isSmall
                          href={`${here}/build?from=${version.id}`}
                          aria-label={`Look at version ${version.number}`}
                        >
                          Look
                        </ButtonLink>
                        <ButtonLink
                          isSmall
                          href={`${here}/talk?version=${version.id}`}
                          aria-label={`Try version ${version.number}`}
                        >
                          Try
                        </ButtonLink>
                      </>
                    )}
                    {mayPublish && !isLive && (
                      <FormDialog
                        open="Make live"
                        of={`version ${version.number}`}
                        isSmall
                        title={`Make version ${version.number} live?`}
                        about="From the next question on, everybody who may use this agent gets this version. Its timetable uses it too."
                        change={makeLive.bind(null, path, version.id)}
                        submit="Make live"
                      />
                    )}
                  </div>
                </Cell>
              </Row>
            );
          })}
        </Table>
      )}
    </Card>
  );
}
