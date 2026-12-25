import { release, removeLabel, setLabel } from "@/app/teams/[team]/prompts/actions";
import { Badge } from "@/components/badge";
import { ButtonLink } from "@/components/button";
import { Card } from "@/components/card";
import { FormDialog } from "@/components/dialog";
import { Field, TextArea } from "@/components/field";
import { NothingHere } from "@/components/nothing-here";
import { Notice } from "@/components/notice";
import { Cell, Row, Table } from "@/components/table";
import type { PromptInside, PromptVersion } from "@/control-plane/schema";
import { newlyNeeded, PRODUCTION } from "@/words/prompts";
import { ago } from "@/words/times";

type Path = { team_id: string; prompt_id: string };
type Parts = {
  path: Path;
  inside: PromptInside;
  shown?: string; // the version whose text is on this page
  live?: PromptVersion;
  mayEdit: boolean;
  mayRelease: boolean;
};

export function Versions({ path, inside, shown, live, mayEdit, mayRelease }: Parts) {
  const { versions, labels, release_needs_approval } = inside;
  const here = `/teams/${path.team_id}/prompts/${path.prompt_id}`;
  return (
    <Card
      title="Versions"
      about="A version never changes. A label such as “production” points to one of them, and programs ask for the label."
      isFlush
    >
      {versions.length === 0 ? (
        <NothingHere title="No version yet">“New version” is where you write the text.</NothingHere>
      ) : (
        <Table label="Versions" columns={["Version", "What is new", "Made", { name: "Actions", isHidden: true }]}>
          {versions.map((version) => (
            <Row key={version.id}>
              <Cell>
                <span className="flex flex-wrap items-center gap-1.5">
                  {version.number}
                  {labels
                    .filter((label) => label.version_id === version.id)
                    .map(({ label }) => (
                      <Badge key={label} tone={label === PRODUCTION ? "good" : "info"}>
                        {label}
                      </Badge>
                    ))}
                </span>
              </Cell>
              <Cell isWide>{version.note || <span className="text-muted">nothing written</span>}</Cell>
              <Cell>
                {ago(version.created_at)}, {version.made_by ?? "somebody who left"}
              </Cell>
              <Cell>
                <div className="flex justify-end gap-1">
                  {version.id !== shown && (
                    <ButtonLink
                      isSmall
                      href={`${here}?version=${version.id}`}
                      aria-label={`Look at version ${version.number}`}
                    >
                      Look
                    </ButtonLink>
                  )}
                  {mayEdit && <LabelIt path={path} version={version} />}
                  {mayRelease && version.id !== live?.id && (
                    <Release path={path} version={version} live={live} needsApproval={release_needs_approval} />
                  )}
                </div>
              </Cell>
            </Row>
          ))}
        </Table>
      )}
      {mayEdit && <OtherLabels path={path} inside={inside} />}
    </Card>
  );
}

type OneVersion = { path: Path; version: PromptVersion };

function LabelIt({ path, version }: OneVersion) {
  return (
    <FormDialog
      open="Label"
      of={`version ${version.number}`}
      isSmall
      title={`Give version ${version.number} a label`}
      about="Such as “staging”, for a program that tries what comes next. If another version has this label now, it moves."
      change={setLabel.bind(null, path, version.id)}
      submit="Set"
    >
      <Field
        label="Label"
        name="label"
        placeholder="staging"
        pattern="[a-z0-9]+(-[a-z0-9]+)*"
        title="Small letters, digits and single dashes, like staging"
        maxLength={60}
        required
      />
    </FormDialog>
  );
}

function Release({
  path,
  version,
  live,
  needsApproval,
}: OneVersion & { live?: PromptVersion; needsApproval: boolean }) {
  const { number } = version;
  const needed = newlyNeeded(version, live);
  return (
    <FormDialog
      open="Release"
      of={`version ${number}`}
      isSmall
      title={`Put version ${number} into production?`}
      about={
        needsApproval
          ? "Somebody else has to approve it. Until then programs get what they get now."
          : "All programs that use this prompt get it within a second."
      }
      change={release.bind(null, path, version.id)}
      submit={needsApproval ? "Ask for it" : "Release"}
    >
      {needed.length > 0 && (
        <Notice kind="warning">
          It needs {needed.map((name) => `“${name}”`).join(" and ")}, which version {live?.number} does not have.
          Programs that do not say it yet will be refused. Change them first, or make a version with a usual value for
          it.
        </Notice>
      )}
      <TextArea label="Why" name="note" rows={3} maxLength={1000} hint="It stays in the audit log." required />
    </FormDialog>
  );
}

/** "production" can only be moved by a release, never taken away. */
function OtherLabels({ path, inside }: { path: Path; inside: PromptInside }) {
  const others = inside.labels.filter(({ label }) => label !== PRODUCTION);
  if (others.length === 0) return null;
  return (
    <div className="border-line flex flex-wrap items-center gap-2 border-t px-5 py-3">
      <span className="text-muted">Take a label away:</span>
      {others.map(({ label, number }) => (
        <FormDialog
          key={label}
          open={label}
          of="take away"
          isSmall
          title={`Take away the label “${label}”?`}
          about={`It points to version ${number}. Programs that ask for this label are refused then.`}
          change={removeLabel.bind(null, path, label)}
          submit="Take away"
          isDanger
        />
      ))}
    </div>
  );
}
