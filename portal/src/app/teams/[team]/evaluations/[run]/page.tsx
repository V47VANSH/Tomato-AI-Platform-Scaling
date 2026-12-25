import type { Metadata } from "next";
import Link from "next/link";

import { stopEvaluation } from "@/app/teams/[team]/evaluations/actions";
import { Answers } from "@/app/teams/[team]/evaluations/[run]/answers";
import { Badge } from "@/components/badge";
import { Card } from "@/components/card";
import { FormDialog } from "@/components/dialog";
import { LookAgain } from "@/components/look-again";
import { NothingHere } from "@/components/nothing-here";
import { Notice } from "@/components/notice";
import { PageHead } from "@/components/page-head";
import { Cell, Row, Table } from "@/components/table";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, Rights } from "@/control-plane/frame";
import type { EvaluatedVariant, Evaluation } from "@/control-plane/schema";
import { accuracy, isOpen, STATES } from "@/words/evaluations";
import { count, duration, rupees } from "@/words/numbers";
import { ago } from "@/words/times";

export const metadata: Metadata = { title: "Comparison" };

/** What one comparison has found: a line for each version with each model, and the answers side by side. */
export default async function EvaluationPage({ params }: { params: Promise<{ team: string; run: string }> }) {
  const { team: team_id, run: run_id } = await params;
  const path = { team_id, run_id };
  const [{ permissions }, { evaluation, variants, items }] = await Promise.all([
    readFrame(team_id),
    look((await controlPlane()).GET("/api/teams/{team_id}/evaluations/{run_id}", { params: { path } })),
  ]);
  const mayStop = isOpen(evaluation) && new Rights(permissions).has("evals.run");
  return (
    <>
      {isOpen(evaluation) && <LookAgain />}
      <PageHead
        title={`Comparison of ${evaluation.prompts.join(", ")}`}
        about={<About team={team_id} evaluation={evaluation} />}
        actions={
          mayStop && (
            <FormDialog
              open="Stop"
              look="danger"
              title="Stop this comparison?"
              about="The answers so far stay."
              change={stopEvaluation.bind(null, path)}
              submit="Stop it"
              isDanger
            />
          )
        }
      />
      {evaluation.problem && <Notice kind="bad">{evaluation.problem}</Notice>}
      <Card
        title="Versions and models"
        about="Accuracy is the average score of the answers, and a request that failed counts as 0. The time is that of the whole answer."
        isFlush
      >
        <Variants team={team_id} variants={variants} />
      </Card>
      <Card
        title="Answers"
        about="First the questions where one was better than another. At most 100 are shown."
        isFlush
      >
        {items.length === 0 ? (
          <NothingHere title="No answer yet">They appear here one after the other.</NothingHere>
        ) : (
          <Answers team={team_id} variants={variants} items={items} />
        )}
      </Card>
    </>
  );
}

function About({ team, evaluation }: { team: string; evaluation: Evaluation }) {
  const { status, done, expected, dataset, dataset_id, judge_model, judge_cost_micro_inr } = evaluation;
  return (
    <>
      <Badge tone={STATES[status].tone}>{STATES[status].word}</Badge> {count(done)} of {count(expected)} answers. Data
      set:{" "}
      <Link
        href={`/teams/${team}/evaluations/datasets/${dataset_id}`}
        prefetch={false}
        className="underline underline-offset-4"
      >
        {dataset}
      </Link>
      . Started {ago(evaluation.created_at)} by {evaluation.requested_by ?? "somebody who has left"}.
      {judge_model && ` ${judge_model} judged for ${rupees(judge_cost_micro_inr)}.`}
    </>
  );
}

function Variants({ team, variants }: { team: string; variants: EvaluatedVariant[] }) {
  return (
    <Table
      label="Versions and models"
      columns={[
        "Version",
        "Model",
        { name: "Accuracy", isNumber: true },
        { name: "Right", isNumber: true },
        { name: "Failed", isNumber: true },
        { name: "Usual time", isNumber: true },
        { name: "95 of 100 within", isNumber: true },
        { name: "Cost", isNumber: true },
      ]}
    >
      {variants.map((variant) => (
        <Row key={variant.id}>
          <Cell>
            <Link
              href={`/teams/${team}/prompts/${variant.prompt_id}?version=${variant.version_id}`}
              prefetch={false}
              className="font-medium underline underline-offset-4"
            >
              Version {variant.number}
            </Link>
          </Cell>
          <Cell>
            <code>{variant.model}</code>
          </Cell>
          <Cell isNumber>
            <strong>{accuracy(variant.accuracy)}</strong>
          </Cell>
          <Cell isNumber>
            {count(variant.right)} of {count(variant.done)}
          </Cell>
          <Cell isNumber>{count(variant.failed)}</Cell>
          <Cell isNumber>{duration(variant.usual_ms)}</Cell>
          <Cell isNumber>{duration(variant.slow_ms)}</Cell>
          <Cell isNumber>{rupees(variant.cost_micro_inr)}</Cell>
        </Row>
      ))}
    </Table>
  );
}
