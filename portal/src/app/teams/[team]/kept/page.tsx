import type { Metadata } from "next";

import { setTextDays, setTextsOfApplication } from "@/app/teams/[team]/kept/actions";
import type { TeamPage } from "@/app/teams/[team]/layout";
import { Badge } from "@/components/badge";
import { Card } from "@/components/card";
import { FormDialog } from "@/components/dialog";
import { Facts } from "@/components/facts";
import { CheckBox, Choice } from "@/components/field";
import { NothingHere } from "@/components/nothing-here";
import { PageHead } from "@/components/page-head";
import { SavedForm } from "@/components/saved-form";
import { Cell, Row, Table } from "@/components/table";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, Rights } from "@/control-plane/frame";
import type { ApplicationTexts } from "@/control-plane/schema";

export const metadata: Metadata = { title: "What is kept" };

const READERS: Record<ApplicationTexts["text_readers"], string> = {
  role: "Everybody whose role can read messages",
  owner: "Of these, only the person who answers for it",
  nobody: "Nobody",
};

export default async function KeptPage({ params }: TeamPage) {
  const { team: id } = await params;
  const [{ permissions }, kept] = await Promise.all([
    readFrame(id),
    look((await controlPlane()).GET("/api/teams/{team_id}/kept", { params: { path: { team_id: id } } })),
  ]);
  const rights = new Rights(permissions);
  return (
    <>
      <PageHead
        title="What is kept"
        about="How long the platform remembers what your team asked, and who may read it."
      />
      <Card
        title="Text of questions and answers"
        about="Personal data is taken out before a text is kept. With fewer days, older texts cannot be read from now on, and are deleted within an hour."
      >
        <SavedForm change={setTextDays.bind(null, id)} submit="Save" mayEdit={rights.has("access.manage")}>
          <Choice label="Kept for" name="text_days" defaultValue={String(kept.text_days)}>
            {[7, 6, 5, 4, 3, 2].map((days) => (
              <option key={days} value={days}>
                {days} days
              </option>
            ))}
            <option value={1}>1 day</option>
            <option value={0}>Not at all</option>
          </Choice>
        </SavedForm>
      </Card>
      <Card title="Everything else" about="The same for all teams.">
        <Facts
          facts={[
            ["Requests, without their text", "90 days"],
            ["Numbers by minute", "7 days"],
            ["Numbers by hour, and every cost", "for good"],
            ["Audit log", "for good"],
            ["Conversations with agents", "90 days after the last question, encrypted"],
          ]}
        />
      </Card>
      <Card
        title="By application"
        about="An application can be stricter than its team. What was kept before stays until its time is over."
        isFlush
      >
        {kept.applications.length === 0 ? (
          <NothingHere title="No application yet" />
        ) : (
          <Applications team={id} applications={kept.applications} mayEdit={rights.has("application_keys.manage")} />
        )}
      </Card>
    </>
  );
}

type Parts = { team: string; applications: ApplicationTexts[]; mayEdit: boolean };

function Applications({ team, applications, mayEdit }: Parts) {
  return (
    <Table
      label="By application"
      columns={["Name", "Text", "Who may read it", ...(mayEdit ? [{ name: "Actions", isHidden: true }] : [])]}
    >
      {applications.map((one) => (
        <Row key={one.id}>
          <Cell isWide>
            <code>{one.name}</code>
          </Cell>
          <Cell>{one.keeps_texts ? "kept" : <Badge tone="info">not kept</Badge>}</Cell>
          <Cell>{READERS[one.text_readers]}</Cell>
          {mayEdit && (
            <Cell>
              <div className="flex justify-end">
                <FormDialog
                  open="Change"
                  of={one.name}
                  isSmall
                  title={`Texts of ${one.name}`}
                  about="To keep more than now, or to let more people read, somebody has to be an admin."
                  change={setTextsOfApplication.bind(null, team, one.id)}
                  submit="Save"
                >
                  <CheckBox label="Keep the text" name="keeps_texts" defaultChecked={one.keeps_texts} />
                  <Choice label="Who may read it" name="text_readers" defaultValue={one.text_readers}>
                    {Object.entries(READERS).map(([value, name]) => (
                      <option key={value} value={value}>
                        {name}
                      </option>
                    ))}
                  </Choice>
                </FormDialog>
              </div>
            </Cell>
          )}
        </Row>
      ))}
    </Table>
  );
}
