import type { Metadata } from "next";

import type { TeamPage } from "@/app/teams/[team]/layout";
import { addSkill, changeSkill, removeSkill } from "@/app/teams/[team]/skills/actions";
import { Badge } from "@/components/badge";
import { ButtonLink } from "@/components/button";
import { Card } from "@/components/card";
import { FormDialog } from "@/components/dialog";
import { CheckBox, Field, TextArea } from "@/components/field";
import { NothingHere } from "@/components/nothing-here";
import { PageHead } from "@/components/page-head";
import { Cell, Row, Table } from "@/components/table";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, Rights } from "@/control-plane/frame";
import type { Skill } from "@/control-plane/schema";
import { count } from "@/words/numbers";
import { ago } from "@/words/times";

export const metadata: Metadata = { title: "Skills" };

export default async function SkillsPage({ params }: TeamPage) {
  const { team: id } = await params;
  const api = await controlPlane();
  const [{ team, permissions }, skills] = await Promise.all([
    readFrame(id),
    look(api.GET("/api/teams/{team_id}/skills", { params: { path: { team_id: id } } })),
  ]);
  const mayEdit = new Rights(permissions).has("agents.edit");
  const inFront = team.is_platform ? "" : " The name of your team is put in front.";
  return (
    <>
      <PageHead
        title="Skills"
        about="How one kind of work is done, written once for many agents. An agent sees the short line, and reads the whole text when it needs it."
        actions={
          mayEdit && (
            <FormDialog open="New skill" look="main" title="New skill" change={addSkill.bind(null, id)} submit="Add">
              <Field
                label="Name"
                name="name"
                placeholder="say-sorry"
                pattern="[a-z0-9]+(-[a-z0-9]+)*"
                title="Small letters, digits and single dashes, like say-sorry"
                maxLength={60}
                hint={`It stays as it is.${inFront}`}
                required
              />
              <SkillFields />
            </FormDialog>
          )
        }
      />
      <Card title="All skills" isFlush>
        {skills.length === 0 ? (
          <NothingHere title="No skill yet">
            If two agents need the same instructions, such as how your team says sorry, write them down here.
          </NothingHere>
        ) : (
          <Table
            label="All skills"
            columns={[
              "Name",
              "Team",
              { name: "Agents that use it", isNumber: true },
              "Last change",
              { name: "Actions", isHidden: true },
            ]}
          >
            {skills.map((skill) => (
              <Row key={skill.id}>
                <Cell isWide>
                  <code className="font-medium">{skill.name}</code>{" "}
                  {!skill.enabled && <Badge tone="warning">switched off</Badge>}
                  <span className="text-muted block text-xs">{skill.description}</span>
                </Cell>
                <Cell>{skill.team}</Cell>
                <Cell isNumber>{count(skill.agents)}</Cell>
                <Cell>
                  {ago(skill.changed_at)}
                  {skill.changed_by && `, ${skill.changed_by}`}
                </Cell>
                <Cell>{skill.is_ours && <Actions team={id} skill={skill} mayEdit={mayEdit} />}</Cell>
              </Row>
            ))}
          </Table>
        )}
      </Card>
    </>
  );
}

function Actions({ team, skill, mayEdit }: { team: string; skill: Skill; mayEdit: boolean }) {
  const path = { team_id: team, skill_id: skill.id };
  return (
    <div className="flex justify-end gap-1">
      <ButtonLink isSmall href={`/teams/${team}/things/${skill.id}`} aria-label={`Who may use it: ${skill.name}`}>
        Who may use it
      </ButtonLink>
      {mayEdit && (
        <>
          <FormDialog
            open="Change"
            of={skill.name}
            isSmall
            title={`Change ${skill.name}`}
            about="It counts from the next question of every agent that uses it."
            change={changeSkill.bind(null, path)}
            submit="Save"
          >
            <SkillFields skill={skill} />
          </FormDialog>
          <FormDialog
            open="Remove"
            of={skill.name}
            look="danger"
            isSmall
            title={`Remove ${skill.name}?`}
            about="The agents that use it go on without it. This cannot be undone."
            change={removeSkill.bind(null, path)}
            submit="Remove"
            isDanger
          />
        </>
      )}
    </div>
  );
}

function SkillFields({ skill }: { skill?: Skill }) {
  return (
    <>
      <Field
        label="When an agent needs it"
        name="description"
        maxLength={500}
        defaultValue={skill?.description}
        placeholder="When somebody complains and we have to say sorry"
        required
      />
      <TextArea
        label="The whole text"
        name="content"
        rows={10}
        maxLength={50_000}
        defaultValue={skill?.content}
        required
      />
      <CheckBox label="Switched on" name="enabled" defaultChecked={skill?.enabled ?? true} />
    </>
  );
}
