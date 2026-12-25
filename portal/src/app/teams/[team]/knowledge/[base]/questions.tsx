import { removeQuestion, saveQuestion } from "@/app/teams/[team]/knowledge/actions";
import { Card } from "@/components/card";
import { FormDialog } from "@/components/dialog";
import { Choice, Field } from "@/components/field";
import { NothingHere } from "@/components/nothing-here";
import { Cell, Row, Table } from "@/components/table";
import type { Asked as AskedNumbers, KnowledgeDocument, KnowledgeInside } from "@/control-plane/schema";

type Parts = { path: { team_id: string; base_id: string }; inside: KnowledgeInside; mayEdit: boolean };

/** Questions that must find a certain document, so that a new version cannot lose an answer without anybody noticing. */
export function Questions({ path, inside, mayEdit }: Parts) {
  const { questions, documents } = inside;
  return (
    <Card
      title="Saved questions"
      about="Before a new version counts, each of them is asked again. Whoever approves it sees what would not be found any more."
      isFlush
      actions={
        mayEdit &&
        documents.length > 0 && (
          <FormDialog
            open="Save a question"
            title="Save a question"
            change={saveQuestion.bind(null, path)}
            submit="Save"
          >
            <Field label="Question" name="question" maxLength={1000} placeholder="Which hotels may I book?" required />
            <Choice label="It must find" name="document">
              {documents.map((document) => (
                <option key={document.id} value={document.id}>
                  {document.name}
                </option>
              ))}
            </Choice>
          </FormDialog>
        )
      }
    >
      {questions.length === 0 ? (
        <NothingHere title="No question yet">Take those that people really ask.</NothingHere>
      ) : (
        <Table
          label="Saved questions"
          columns={["Question", "It must find", ...(mayEdit ? [{ name: "Actions", isHidden: true }] : [])]}
        >
          {questions.map(({ id, question, document }) => (
            <Row key={id}>
              <Cell isWide>{question}</Cell>
              <Cell>{document}</Cell>
              {mayEdit && (
                <Cell>
                  <div className="flex justify-end">
                    <FormDialog
                      open="Remove"
                      of={question}
                      isSmall
                      look="danger"
                      title="Remove this question?"
                      about={question}
                      change={removeQuestion.bind(null, { ...path, question_id: id })}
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

export function Asked({ asked, documents }: { asked: AskedNumbers; documents: KnowledgeDocument[] }) {
  if (asked.searches === 0) return null;
  const neverFound = documents.filter((document) => document.found === 0 && document.version !== null);
  return (
    <Card
      title="What people looked for"
      about={`In the last 30 days: ${asked.searches} searches, and ${asked.without_answer} of them found nothing. Personal data is hidden.`}
    >
      <div className="grid gap-6 sm:grid-cols-2">
        <List title="Nothing was found for" lines={asked.unanswered} otherwise="Every question found something." />
        <List
          title="Documents that nobody found"
          lines={neverFound.map((document) => document.name)}
          otherwise="Every document was found."
        />
      </div>
    </Card>
  );
}

function List({ title, lines, otherwise }: { title: string; lines: string[]; otherwise: string }) {
  return (
    <section>
      <h3 className="mb-1.5 font-medium">{title}</h3>
      {lines.length === 0 ? (
        <p className="text-muted">{otherwise}</p>
      ) : (
        <ul className="grid list-disc gap-1 pl-4">
          {lines.map((line) => (
            <li key={line} className="break-words">
              {line}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
