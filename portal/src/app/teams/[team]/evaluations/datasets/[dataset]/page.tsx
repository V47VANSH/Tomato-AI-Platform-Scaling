import type { Metadata } from "next";

import {
  addFile,
  addQuestion,
  changeDataset,
  removeDataset,
  removeQuestion,
} from "@/app/teams/[team]/evaluations/actions";
import { ButtonLink } from "@/components/button";
import { Card } from "@/components/card";
import { FormDialog } from "@/components/dialog";
import { Choice, Field, TextArea } from "@/components/field";
import { NothingHere } from "@/components/nothing-here";
import { PageHead } from "@/components/page-head";
import { Cell, Row, Table } from "@/components/table";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, Rights } from "@/control-plane/frame";
import type { Dataset, DatasetItem } from "@/control-plane/schema";
import { SCORERS } from "@/words/evaluations";

export const metadata: Metadata = { title: "Data set" };

type Path = { team_id: string; dataset_id: string };

/** The questions of one data set. None is ever changed, so two comparisons with it can be compared too. */
export default async function DatasetPage({ params }: { params: Promise<{ team: string; dataset: string }> }) {
  const { team: team_id, dataset: dataset_id } = await params;
  const path = { team_id, dataset_id };
  const [{ permissions }, { dataset, items }] = await Promise.all([
    readFrame(team_id),
    look((await controlPlane()).GET("/api/teams/{team_id}/datasets/{dataset_id}", { params: { path } })),
  ]);
  const mayEdit = new Rights(permissions).has("evals.run");
  return (
    <>
      <PageHead
        title={dataset.name}
        about={dataset.description || "A data set of this team"}
        actions={mayEdit && <Actions path={path} dataset={dataset} />}
      />
      <Card
        title="Questions"
        about="Everybody in this team can read them. Use invented or cleaned examples, never the data of real customers."
        actions={mayEdit && <NewQuestions path={path} />}
        isFlush
      >
        {items.length === 0 ? (
          <NothingHere title="No question yet">Add one by hand, or many from a file.</NothingHere>
        ) : (
          <Table
            label="Questions"
            columns={["Question", "Expected", "How it is compared", { name: "Actions", isHidden: true }]}
          >
            {items.map((item) => (
              <Question key={item.id} path={path} item={item} mayEdit={mayEdit} />
            ))}
          </Table>
        )}
      </Card>
    </>
  );
}

function Actions({ path, dataset }: { path: Path; dataset: Dataset }) {
  return (
    <>
      <FormDialog open="Change" title={`Change ${dataset.name}`} change={changeDataset.bind(null, path)} submit="Save">
        <Field label="Name" name="name" maxLength={100} defaultValue={dataset.name} required />
        <Field label="What it is for" name="description" maxLength={500} defaultValue={dataset.description} />
      </FormDialog>
      <FormDialog
        open="Remove"
        look="danger"
        title={`Remove ${dataset.name}?`}
        about="Its questions go too, and all comparisons that were made with it. This cannot be undone."
        change={removeDataset.bind(null, path)}
        submit="Remove"
        isDanger
      />
      {dataset.items > 0 && (
        <ButtonLink look="main" href={`/teams/${path.team_id}/evaluations/new?dataset=${path.dataset_id}`}>
          Compare with it
        </ButtonLink>
      )}
    </>
  );
}

function NewQuestions({ path }: { path: Path }) {
  return (
    <>
      <FormDialog
        open="Add from a file"
        title="Add questions from a file"
        about={
          <>
            A table (CSV) with names in its first line: <code>expected</code>, and if needed <code>message</code>,{" "}
            <code>scorer</code> and one column for each variable of the prompt. Or a JSON object in each line.
          </>
        }
        change={addFile.bind(null, path)}
        submit="Add them"
      >
        <Field label="File" name="file" type="file" accept=".csv,.jsonl,.txt" className="py-1.5" required />
      </FormDialog>
      <FormDialog open="Add a question" title="Add a question" change={addQuestion.bind(null, path)} submit="Add it">
        <TextArea
          label="Variables of the prompt"
          name="variables"
          rows={2}
          placeholder="customer = Asha"
          hint="One in each line. Empty if the prompt has none."
        />
        <TextArea label="What the user writes" name="message" rows={2} hint="It comes after the prompt." />
        <TextArea label="Expected answer" name="expected" rows={3} required />
        <Choice
          label="How it is compared"
          name="scorer"
          hint="Same fields: the expected answer is a JSON object, and each of its fields counts. A model judges: write what a good answer has to say."
        >
          {Object.entries(SCORERS).map(([scorer, name]) => (
            <option key={scorer} value={scorer}>
              {name}
            </option>
          ))}
        </Choice>
      </FormDialog>
    </>
  );
}

function Question({ path, item, mayEdit }: { path: Path; item: DatasetItem; mayEdit: boolean }) {
  const { variables, message, expected, scorer } = item;
  return (
    <Row>
      <Cell isWide>
        {message && <p className="whitespace-pre-wrap">{message}</p>}
        <p className="text-muted text-xs">
          {Object.entries(variables)
            .map(([name, value]) => `${name} = ${value}`)
            .join(", ")}
        </p>
      </Cell>
      <Cell isWide>
        <span className="whitespace-pre-wrap">{expected}</span>
      </Cell>
      <Cell>{SCORERS[scorer]}</Cell>
      <Cell>
        {mayEdit && (
          <div className="flex justify-end">
            <FormDialog
              open="Remove"
              of={message || expected}
              look="danger"
              isSmall
              title="Remove this question?"
              about="Its answers disappear from older comparisons too, for all versions alike."
              change={removeQuestion.bind(null, { ...path, item_id: item.id })}
              submit="Remove"
              isDanger
            />
          </div>
        )}
      </Cell>
    </Row>
  );
}
