import type { Metadata } from "next";
import Link from "next/link";

import { addDataset } from "@/app/teams/[team]/evaluations/actions";
import type { TeamPage } from "@/app/teams/[team]/layout";
import { Badge } from "@/components/badge";
import { ButtonLink } from "@/components/button";
import { Card } from "@/components/card";
import { FormDialog } from "@/components/dialog";
import { Field } from "@/components/field";
import { LookAgain } from "@/components/look-again";
import { NothingHere } from "@/components/nothing-here";
import { PageHead } from "@/components/page-head";
import { Cell, Row, Table } from "@/components/table";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, Rights } from "@/control-plane/frame";
import type { Dataset, Evaluation } from "@/control-plane/schema";
import { isOpen, STATES } from "@/words/evaluations";
import { count } from "@/words/numbers";
import { ago } from "@/words/times";

export const metadata: Metadata = { title: "Evaluations" };

const LINK = "font-medium underline underline-offset-4";

export default async function EvaluationsPage({ params }: TeamPage) {
  const { team } = await params;
  const path = { params: { path: { team_id: team } } };
  const api = await controlPlane();
  const [{ permissions }, evaluations, datasets] = await Promise.all([
    readFrame(team),
    look(api.GET("/api/teams/{team_id}/evaluations", path)),
    look(api.GET("/api/teams/{team_id}/datasets", path)),
  ]);
  const mayRun = new Rights(permissions).has("evals.run");
  return (
    <>
      {evaluations.some(isOpen) && <LookAgain />}
      <PageHead
        title="Evaluations"
        about="Is the new version of a prompt better, and does a cheaper model do as well? The same questions go to each of them, and the answers are compared."
        actions={
          mayRun &&
          datasets.length > 0 && (
            <ButtonLink look="main" href={`/teams/${team}/evaluations/new`}>
              New comparison
            </ButtonLink>
          )
        }
      />
      <Card title="Comparisons" about="They are kept for 90 days." isFlush>
        <Comparisons team={team} evaluations={evaluations} />
      </Card>
      <Card
        title="Data sets"
        about="Questions whose good answer is known."
        actions={mayRun && <NewDataset team={team} />}
        isFlush
      >
        <Datasets team={team} datasets={datasets} />
      </Card>
    </>
  );
}

function NewDataset({ team }: { team: string }) {
  return (
    <FormDialog open="New data set" title="New data set" change={addDataset.bind(null, team)} submit="Go on">
      <Field label="Name" name="name" maxLength={100} placeholder="Refund questions" required />
      <Field label="What it is for" name="description" maxLength={500} />
    </FormDialog>
  );
}

function Comparisons({ team, evaluations }: { team: string; evaluations: Evaluation[] }) {
  if (evaluations.length === 0) {
    return (
      <NothingHere title="No comparison yet">
        First make a data set with some questions. Twenty good ones say more than none.
      </NothingHere>
    );
  }
  return (
    <Table
      label="Comparisons"
      columns={["Prompt", "Data set", "State", { name: "Answers", isNumber: true }, "Started"]}
    >
      {evaluations.map((run) => (
        <Row key={run.id}>
          <Cell>
            <Link href={`/teams/${team}/evaluations/${run.id}`} prefetch={false} className={LINK}>
              {run.prompts.join(", ")}
            </Link>
          </Cell>
          <Cell>{run.dataset}</Cell>
          <Cell>
            <Badge tone={STATES[run.status].tone}>{STATES[run.status].word}</Badge>
          </Cell>
          <Cell isNumber>
            {count(run.done)} of {count(run.expected)}
          </Cell>
          <Cell>
            {ago(run.created_at)}
            <span className="text-muted block text-xs">{run.requested_by ?? "somebody who has left"}</span>
          </Cell>
        </Row>
      ))}
    </Table>
  );
}

function Datasets({ team, datasets }: { team: string; datasets: Dataset[] }) {
  if (datasets.length === 0) {
    return <NothingHere title="No data set yet">Write questions by hand, or bring them in a file.</NothingHere>;
  }
  return (
    <Table label="Data sets" columns={["Name", { name: "Questions", isNumber: true }, "Made"]}>
      {datasets.map((dataset) => (
        <Row key={dataset.id}>
          <Cell isWide>
            <Link href={`/teams/${team}/evaluations/datasets/${dataset.id}`} prefetch={false} className={LINK}>
              {dataset.name}
            </Link>
            <span className="text-muted block text-xs">{dataset.description}</span>
          </Cell>
          <Cell isNumber>{count(dataset.items)}</Cell>
          <Cell>{ago(dataset.created_at)}</Cell>
        </Row>
      ))}
    </Table>
  );
}
