import Link from "next/link";

import { decideAboutVersion } from "@/app/teams/[team]/knowledge/actions";
import { Badge } from "@/components/badge";
import { Card } from "@/components/card";
import { FormDialog } from "@/components/dialog";
import { TextArea } from "@/components/field";
import { Notice } from "@/components/notice";
import type { DocumentVersion, VersionText } from "@/control-plane/schema";
import { isBeingRead, nameOfFinding, sizeOf, stateOfVersion } from "@/words/knowledge";
import { day, moment } from "@/words/times";

type Path = { team_id: string; base_id: string; document_id: string };
type Parts = { version: DocumentVersion; path: Path; text?: VersionText; mayEdit: boolean };

/** One version, with everything that somebody has to know before they approve it. text: only of the one that is open. */
export function Version({ version, path, text, mayEdit }: Parts) {
  const { word, tone } = stateOfVersion(version);
  const lost = version.answers.filter((answer) => !answer.is_found);
  const isWaiting = version.decision === "waiting" && !isBeingRead(version);
  const time = [
    version.valid_from && `counts from ${day(version.valid_from)}`,
    version.valid_until && `last day ${day(version.valid_until)}`,
  ].filter(Boolean);
  return (
    <Card
      title={`Version ${version.number}`}
      about={[
        `${version.file_name}, ${sizeOf(version.size)}`,
        `from ${version.uploaded_by}, ${moment(version.uploaded_at)}`,
        ...time,
      ].join(" · ")}
      actions={
        <>
          <Badge tone={tone}>{word}</Badge>
          {isWaiting && mayEdit && <Decision version={version} path={path} />}
        </>
      }
    >
      <div className="grid gap-4">
        {version.problem && <Notice kind="bad">{version.problem}</Notice>}
        {version.decided_by && (
          <p className="text-muted break-words">
            {version.decision === "refused" ? "Refused" : "Approved"} by {version.decided_by}
            {version.reason && `: ${version.reason}`}
          </p>
        )}
        {version.findings.length > 0 && (
          <Notice kind="warning">
            <p className="font-medium">Please look at these places before you approve it:</p>
            <ul className="mt-1 grid gap-1">
              {version.findings.map(({ kind, count, example }) => (
                <li key={kind} className="break-words">
                  {nameOfFinding(kind)} ({count}): “{example}”
                </li>
              ))}
            </ul>
          </Notice>
        )}
        {lost.length > 0 && (
          <Notice kind="warning">
            <p className="font-medium">With this version, these saved questions do not find their document:</p>
            <ul className="mt-1 list-disc pl-4">
              {lost.map(({ question }) => (
                <li key={question}>{question}</li>
              ))}
            </ul>
          </Notice>
        )}
        {version.answers.length > 0 && lost.length === 0 && (
          <p className="text-good">All {version.answers.length} saved questions find their document.</p>
        )}
        {text ? (
          <Text text={text} />
        ) : (
          <Link
            href={`/teams/${path.team_id}/knowledge/${path.base_id}/${path.document_id}?version=${version.id}`}
            prefetch={false}
            scroll={false}
            className="w-fit underline underline-offset-4"
          >
            Read it
          </Link>
        )}
      </div>
    </Card>
  );
}

function Text({ text }: { text: VersionText }) {
  if (!text.text) return null;
  const looks = { same: "text-muted", removed: "bg-bad-soft text-bad", added: "bg-good-soft text-good" };
  const signs = { same: " ", removed: "−", added: "+" };
  return (
    <>
      {text.changes.length > 0 && (
        <section>
          <h3 className="mb-1.5 font-medium">What is different from the version that counts today</h3>
          <pre tabIndex={0} className="bg-raised max-h-96 overflow-auto rounded-lg p-3 text-xs whitespace-pre-wrap">
            {text.changes.map(({ kind, text: line }, place) => (
              <span key={place} className={`block ${looks[kind]}`}>
                {signs[kind]} {line}
              </span>
            ))}
          </pre>
        </section>
      )}
      <details open={text.changes.length === 0}>
        <summary className="cursor-pointer font-medium">What could be read in it</summary>
        <pre
          tabIndex={0}
          className="bg-raised mt-1.5 max-h-96 overflow-auto rounded-lg p-3 text-xs whitespace-pre-wrap"
        >
          {text.text}
        </pre>
      </details>
    </>
  );
}

function Decision({ version, path }: { version: DocumentVersion; path: Path }) {
  const which = { ...path, version_id: version.id };
  const name = `version ${version.number}`;
  return (
    <>
      {version.state === "ready" &&
        (version.is_mine ? (
          <span className="text-muted text-xs">Somebody else approves it, because it is from you</span>
        ) : (
          <FormDialog
            open="Approve"
            of={name}
            look="main"
            isSmall
            title={`Approve ${name}?`}
            about="From the next search on it takes the place of the old one, or from its first day."
            change={decideAboutVersion.bind(null, which, true)}
            submit="Approve"
          />
        ))}
      <FormDialog
        open="Refuse"
        of={name}
        look="danger"
        isSmall
        title={`Refuse ${name}?`}
        change={decideAboutVersion.bind(null, which, false)}
        submit="Refuse"
        isDanger
      >
        <TextArea label="Why" name="reason" rows={3} maxLength={1000} required />
      </FormDialog>
    </>
  );
}
