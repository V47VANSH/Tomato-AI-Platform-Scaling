import { DataLevelField, HeadersField, KeyField } from "@/app/teams/[team]/providers/fields";
import { CheckBox, Field, TextArea } from "@/components/field";
import type { ToolServer } from "@/control-plane/schema";
import { works } from "@/words/tools";

export function NameField({ inFront, placeholder }: { inFront: string; placeholder: string }) {
  return (
    <Field
      label="Name"
      name="name"
      placeholder={placeholder}
      pattern="[a-z0-9]+(-[a-z0-9]+)*"
      title="Small letters, digits and single dashes, like order-system"
      maxLength={60}
      hint={`It is part of the address for programs: /mcp/${inFront}NAME. It stays as it is.`}
      required
    />
  );
}

export function DescriptionField({ server }: { server?: ToolServer }) {
  return (
    <TextArea
      label="What it is for"
      name="description"
      rows={2}
      maxLength={1000}
      defaultValue={server?.description}
      hint="Models read it too."
    />
  );
}

/** Where a server is, how we prove who we are, and what may be sent there. */
export function ServerFields({ server }: { server?: ToolServer }) {
  return (
    <>
      <Field
        label="Address"
        name="url"
        defaultValue={server?.url ?? undefined}
        placeholder="https://tools.example.com/mcp"
        hint="Of a server that speaks MCP over HTTP. It has to be a public address."
        required
      />
      <KeyField
        hint={
          server
            ? "Empty: the key stays as it is."
            : "Sent as “Authorization: Bearer …”. It is kept encrypted, and nobody can read it again. Empty: the server needs no key."
        }
      />
      <HeadersField
        hint={server ? "Empty: they stay as they are." : "One on each line, kept like the key. Most need none."}
      />
      <DataLevelField chosen={server?.data_level} />
    </>
  );
}

/** The tools that this team has, to tick, and a name for each. */
export function ChoiceOfTools({ servers, chosen }: { servers: ToolServer[]; chosen?: ToolServer }) {
  const all = servers
    .filter((server) => server.kind === "remote" && server.enabled)
    .flatMap((server) => server.tools.filter((tool) => tool.has_team && works(tool)).map((tool) => ({ server, tool })));
  if (all.length === 0) return <p className="text-muted">Your team has no approved tool yet.</p>;
  const before = new Map(chosen?.tools.map((tool) => [tool.id, tool.name]));
  return (
    <fieldset className="grid gap-2">
      <legend className="mb-1.5 font-medium">Tools, and what each is called here</legend>
      <div className="border-line grid max-h-80 gap-2.5 overflow-y-auto rounded-lg border p-3">
        {all.map(({ server, tool }) => (
          <div key={tool.id} className="grid items-center gap-2 sm:grid-cols-[1fr_12rem]">
            <CheckBox
              label={`${server.name}/${tool.name}`}
              name="tools"
              value={tool.id}
              defaultChecked={before.has(tool.id)}
            />
            <input
              name={`name of ${tool.id}`}
              aria-label={`Name of ${server.name}/${tool.name}`}
              defaultValue={before.get(tool.id) ?? tool.name}
              pattern="[A-Za-z0-9_.\-]+"
              title="Letters, digits, and _ . -"
              maxLength={64}
              className="border-line bg-surface h-8 rounded-lg border px-2 font-mono text-xs"
              required
            />
          </div>
        ))}
      </div>
    </fieldset>
  );
}
