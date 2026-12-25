import { CheckBox, Choice, Field, TextArea } from "@/components/field";
import type { KnowledgeBase, KnowledgeDocument, Member } from "@/control-plane/schema";
import { DATA_LEVELS } from "@/words/providers";

export function NameField({ inFront }: { inFront: string }) {
  return (
    <Field
      label="Name"
      name="name"
      placeholder="travel-rules"
      pattern="[a-z0-9]+(-[a-z0-9]+)*"
      title="Small letters, digits and single dashes, like travel-rules"
      maxLength={60}
      hint={`It is part of the address for programs: /mcp/${inFront}NAME. It stays as it is.`}
      required
    />
  );
}

export function AboutFields({ base }: { base?: Pick<KnowledgeBase, "description" | "data_level"> }) {
  return (
    <>
      <TextArea
        label="What is written in it"
        name="description"
        rows={2}
        maxLength={1000}
        defaultValue={base?.description}
        placeholder="The rules for business trips, hotels and expenses"
        hint="Models read it, to know when to look here."
        required
      />
      <Choice
        label="The most sensitive thing that is written in it"
        name="data_level"
        defaultValue={base?.data_level ?? "internal"}
      >
        {Object.entries(DATA_LEVELS).map(([level, { about }]) => (
          <option key={level} value={level}>
            {about}
          </option>
        ))}
      </Choice>
    </>
  );
}

/** For a combined base: documents of all bases that the team has. */
export function ChoiceOfDocuments({ documents, chosen }: { documents: KnowledgeDocument[]; chosen?: string[] }) {
  if (documents.length === 0) return <p className="text-muted">Your team has no document yet.</p>;
  return (
    <fieldset className="grid gap-2">
      <legend className="mb-1.5 font-medium">Documents</legend>
      <div className="border-line grid max-h-80 gap-2.5 overflow-y-auto rounded-lg border p-3">
        {documents.map((document) => (
          <CheckBox
            key={document.id}
            label={document.name}
            hint={document.base}
            name="documents"
            value={document.id}
            defaultChecked={chosen?.includes(document.id)}
          />
        ))}
      </div>
    </fieldset>
  );
}

export function FileFields() {
  return (
    <>
      <Field
        label="File"
        name="file"
        type="file"
        accept=".md,.markdown,.txt,.pdf,.docx"
        className="pt-1.5"
        hint="Markdown, text, PDF or Word, up to 5 MB. Text in pictures cannot be read."
        required
      />
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Counts from" name="valid_from" type="date" hint="Empty: when it is approved." />
        <Field label="Last day" name="valid_until" type="date" hint="Empty: it has no end." />
      </div>
    </>
  );
}

export function ResponsibleField({ members, chosen }: { members: Member[]; chosen?: string | null }) {
  return (
    <Choice label="Who is responsible for it" name="responsible" defaultValue={chosen ?? ""}>
      <option value="">nobody</option>
      {members.map((member) => (
        <option key={member.id} value={member.id}>
          {member.name}
        </option>
      ))}
    </Choice>
  );
}
