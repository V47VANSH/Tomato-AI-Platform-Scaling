import Link from "next/link";

import { askForApproval, replaceCredential, saveCustomModel } from "@/app/teams/[team]/models/actions";
import { ModelDialog, PriceDialog, PriceFields, Prices } from "@/app/teams/[team]/models/providers";
import { Badge } from "@/components/badge";
import { Card } from "@/components/card";
import { FormDialog } from "@/components/dialog";
import { CheckBox, Field, TextArea } from "@/components/field";
import { NothingHere } from "@/components/nothing-here";
import { Cell, Row, Table } from "@/components/table";
import type { Provider } from "@/control-plane/schema";

type May = { mayPrepare: boolean; mayManage: boolean; mayPrice: boolean };
type Parts = { team: string; providers: Provider[] } & May;

/** Any server that speaks OpenAI's format. One person prepares it, and another one opens it for all teams. */
export function CustomModels({ team, providers, ...may }: Parts) {
  return (
    <Card
      title="Custom models"
      about="Any server that speaks OpenAI's format. The Platform team can try it at once. A second person then opens it for all teams."
      isFlush
      actions={may.mayPrepare && <CustomModelDialog open="New custom model" title="New custom model" />}
    >
      {providers.length === 0 ? (
        <NothingHere title="No custom model yet" />
      ) : (
        <Table
          label="Custom models"
          columns={[
            "Model",
            "State",
            "Price of a million tokens, read and written",
            { name: "Actions", isHidden: true },
          ]}
        >
          {providers.map((provider) => (
            <Row key={provider.id}>
              <Cell isWide>
                <code className="font-medium">{provider.name}</code>
                <span className="text-muted block text-xs break-all">{provider.base_url}</span>
                <span className="text-muted block text-xs">
                  Prepared by {provider.preparer ?? "somebody who left"},{" "}
                  {provider.credential ? "with a key" : "without a key"}
                </span>
              </Cell>
              <Cell>
                <State team={team} provider={provider} />
              </Cell>
              <Cell>{provider.models[0] && <Prices model={provider.models[0]} />}</Cell>
              <Cell>
                <Changes provider={provider} {...may} />
              </Cell>
            </Row>
          ))}
        </Table>
      )}
    </Card>
  );
}

function State({ team, provider }: { team: string; provider: Provider }) {
  if (provider.waiting_request) {
    return (
      <Link href={`/teams/${team}/change-requests`} prefetch={false}>
        <Badge tone="info">waits for approval</Badge>
      </Link>
    );
  }
  if (provider.is_approved) {
    const isOn = provider.enabled && provider.models.some((model) => model.enabled);
    return isOn ? <Badge tone="good">for all teams</Badge> : <Badge tone="warning">switched off</Badge>;
  }
  return provider.enabled ? <Badge>only the Platform team</Badge> : <Badge tone="bad">refused</Badge>;
}

function Changes({ provider, mayPrepare, mayManage, mayPrice }: { provider: Provider } & May) {
  const model = provider.models[0]; // a custom provider has exactly one
  const isOpen = !provider.is_approved && !provider.waiting_request; // while somebody decides, it stays as it is
  return (
    <div className="flex flex-wrap justify-end gap-1">
      {mayPrepare && isOpen && provider.enabled && (
        <FormDialog
          open="Ask for approval"
          of={provider.name}
          isSmall
          title={`Open ${provider.name} for all teams?`}
          about="Somebody else of the Platform team decides. Until then nobody can change it."
          change={askForApproval.bind(null, provider.id)}
          submit="Ask"
        >
          <TextArea label="Why" name="note" rows={3} maxLength={1000} required />
        </FormDialog>
      )}
      {mayPrepare && isOpen && (
        <CustomModelDialog open="Change" title={`Change ${provider.name}`} provider={provider} />
      )}
      {mayManage && (
        <FormDialog
          open="New key"
          of={provider.name}
          isSmall
          title={`A new key for ${provider.name}`}
          about="It is kept encrypted. Nobody can read it again, not even here."
          change={replaceCredential.bind(null, provider.id)}
          submit="Save"
        >
          <KeyField hint="Empty: the server needs no key." />
        </FormDialog>
      )}
      {provider.is_approved && model && (
        <>
          {mayPrice && <PriceDialog model={model} />}
          {mayManage && <ModelDialog model={model} />}
        </>
      )}
    </div>
  );
}

function CustomModelDialog({ open, title, provider }: { open: string; title: string; provider?: Provider }) {
  const model = provider?.models[0];
  const price = model?.prices[0];
  const isOurs = price?.source_url === provider?.base_url; // nobody publishes the price of our own server
  return (
    <FormDialog
      open={open}
      of={provider?.name}
      look={provider ? "plain" : "main"}
      isSmall={!!provider}
      title={title}
      change={saveCustomModel.bind(null, provider?.id ?? null)}
      submit="Save"
    >
      <Field
        label="Name"
        name="name"
        defaultValue={provider?.name}
        placeholder="kitchen-model"
        pattern="[a-z0-9]+(-[a-z0-9]+)*"
        title="Small letters, digits and single dashes, like kitchen-model"
        maxLength={60}
        hint="What a caller writes as the model."
        required
      />
      <Field
        label="Address"
        name="base_url"
        defaultValue={provider?.base_url}
        placeholder="https://models.example.com/v1"
        hint="Without /chat/completions at the end. It has to be a public address."
        required
      />
      <Field
        label="Its name on that server"
        name="upstream_name"
        defaultValue={model?.upstream_name}
        placeholder="llama-4-scout"
        required
      />
      <KeyField hint={provider ? "Empty: the key stays as it is." : "Empty: the server needs no key."} />
      <Field
        label="Longest conversation, in tokens"
        name="context_window"
        inputMode="numeric"
        defaultValue={model?.context_window}
        placeholder="131072"
        required
      />
      <PriceFields input={price?.input_micro_inr_per_mtok} output={price?.output_micro_inr_per_mtok} />
      <Field
        label="Where the price is written"
        name="source"
        type="url"
        defaultValue={isOurs ? "" : price?.source_url}
        hint="Empty for a server of our own."
      />
      <div className="grid gap-2">
        <CheckBox label="It can use tools" name="supports_tools" defaultChecked={model?.supports_tools} />
        <CheckBox
          label="It can answer in a given JSON form"
          name="supports_json_schema"
          defaultChecked={model?.supports_json_schema}
        />
      </div>
    </FormDialog>
  );
}

function KeyField({ hint }: { hint: string }) {
  return <Field label="Key of the server" name="credential" type="password" autoComplete="new-password" hint={hint} />;
}
