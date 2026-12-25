import type { Metadata } from "next";

import { takeAccessBack } from "@/app/teams/[team]/access/actions";
import type { TeamPage } from "@/app/teams/[team]/layout";
import { Card } from "@/components/card";
import { FormDialog } from "@/components/dialog";
import { NoRight } from "@/components/no-right";
import { NothingHere } from "@/components/nothing-here";
import { PageHead } from "@/components/page-head";
import { Cell, Row, Table } from "@/components/table";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, Rights } from "@/control-plane/frame";
import { THINGS } from "@/words/things";
import { ago, day } from "@/words/times";

export const metadata: Metadata = { title: "Unused access" };

export default async function UnusedAccessPage({ params }: TeamPage) {
  const { team: id } = await params;
  const { permissions } = await readFrame(id);
  if (!new Rights(permissions).has("access.manage")) return <NoRight needed="Decide who may use what the team has" />;
  const unused = await look(
    (await controlPlane()).GET("/api/teams/{team_id}/unused-access", { params: { path: { team_id: id } } }),
  );
  return (
    <>
      <PageHead
        title="Unused access"
        about="What your team gave to a person or an application by name, more than a month ago, and what nobody has used for a month. Whoever needs it again can ask for it."
      />
      <Card title="Given, and not used" isFlush>
        {unused.length === 0 ? (
          <NothingHere title="Everything that was given is used">Or it is too new to judge.</NothingHere>
        ) : (
          <Table
            label="Given, and not used"
            columns={["What", "For", "Given", "Last used", { name: "Actions", isHidden: true }]}
          >
            {unused.map((one) => (
              <Row key={one.grant_id}>
                <Cell isWide>
                  <code>{one.thing}</code> <span className="text-muted text-xs">{THINGS[one.kind].one}</span>
                </Cell>
                <Cell>{one.to_name ?? "somebody who left"}</Cell>
                <Cell>{day(one.given_at)}</Cell>
                <Cell>{one.last_used_at ? ago(one.last_used_at) : "never"}</Cell>
                <Cell>
                  <div className="flex justify-end">
                    <FormDialog
                      open="Take back"
                      of={`${one.thing} from ${one.to_name ?? "somebody who left"}`}
                      look="danger"
                      isSmall
                      title={`Take ${one.thing} back?`}
                      about="It stops working for them within a second, unless they have it in another way too."
                      change={takeAccessBack.bind(null, id, one.thing_id, one.grant_id)}
                      submit="Take back"
                      isDanger
                    />
                  </div>
                </Cell>
              </Row>
            ))}
          </Table>
        )}
      </Card>
    </>
  );
}
