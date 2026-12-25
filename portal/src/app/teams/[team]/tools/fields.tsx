import { DataLevelField, HeadersField, KeyField } from "@/app/teams/[team]/providers/fields";
import { CheckBox, Choice, Field, TextArea } from "@/components/field";
import type { KnownServer, ToolServer } from "@/control-plane/schema";
import { works } from "@/words/tools";

export function NameField({ inFront, name, placeholder }: { inFront: string; name?: string; placeholder: string }) {
  return (
    <Field
      label="Name"
      name="name"
      defaultValue={name}
      placeholder={placeholder}
      pattern="[a-z0-9]+(-[a-z0-9]+)*"
      title="Small letters, digits and single dashes, like order-system"
      maxLength={60}
      hint={`It is part of the address for programs: /mcp/${inFront}NAME. It stays as it is.`}
      required
    />
  );
}

export function DescriptionField({ text }: { text?: string }) {
  return (
    <TextArea
      label="What it is for"
      name="description"
      rows={2}
      maxLength={1000}
      defaultValue={text}
      hint="Models read it too."
    />
  );
}

export function DocumentField() {
  return (
    <TextArea
      label="Its OpenAPI document"
      name="document"
      rows={10}
      maxLength={1_000_000}
      spellCheck={false}
      className="font-mono text-xs"
      placeholder="openapi: 3.1.0"
      hint="Version 3, in JSON or YAML. Please copy the whole text in here."
      required
    />
  );
}

type ServerParts = { server?: ToolServer; known?: KnownServer; isService?: boolean };

/** Some places know only programs that a person has registered there by hand. */
export function ClientFields({ hint }: { hint: string }) {
  return (
    <>
      <Field label="Client id" name="client_id" maxLength={500} autoComplete="off" hint={hint} />
      <Field label="Client secret" name="client_secret" type="password" maxLength={2000} autoComplete="new-password" />
    </>
  );
}

function SignInField({ chosen }: { chosen: "key" | "person" }) {
  return (
    <Choice
      label="Under whose name are its tools used?"
      name="sign_in"
      defaultValue={chosen}
      hint="With their own accounts, each person sees only what they may see there. Applications cannot use such a server."
    >
      <option value="key">All together, with one key or none</option>
      <option value="person">Everybody signs in there with their own account</option>
    </Choice>
  );
}

/** Where a server is, how we prove who we are, and what may be sent there. */
export function ServerFields({ server, known, isService = server?.kind === "openapi" }: ServerParts) {
  return (
    <>
      <Field
        label="Address"
        name="url"
        defaultValue={server?.url ?? known?.url}
        placeholder={isService ? "https://api.example.com/v1" : "https://tools.example.com/mcp"}
        hint={
          isService
            ? "What is the same for all calls. Empty: what the document says."
            : "Of a server that speaks MCP over HTTP. It has to be a public address."
        }
        required={!isService || !!server}
      />
      {!isService && <SignInField chosen={server?.sign_in ?? (known?.sign_in === "person" ? "person" : "key")} />}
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
      {!isService && (
        <details>
          <summary className="cursor-pointer text-sm">Signing in there needs a client id</summary>
          <div className="mt-3 grid gap-4">
            <ClientFields hint="Only if that place wants us registered by hand, as GitHub does. People come back to /tools/signed-in of this console." />
          </div>
        </details>
      )}
      <DataLevelField chosen={server?.data_level} />
    </>
  );
}

/** The tools that this team has, to tick, and a name for each. */
export function ChoiceOfTools({ servers, chosen }: { servers: ToolServer[]; chosen?: ToolServer }) {
  const all = servers
    .filter((server) => server.kind !== "virtual" && server.enabled)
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
