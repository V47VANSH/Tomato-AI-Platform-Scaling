import { addPrice, changeModel, switchProvider } from "@/app/teams/[team]/models/actions";
import { PriceSource } from "@/app/teams/[team]/models/models";
import { Badge } from "@/components/badge";
import { Card } from "@/components/card";
import { FormDialog } from "@/components/dialog";
import { CheckBox, Field } from "@/components/field";
import { Cell, Row, Table } from "@/components/table";
import type { ModelOfProvider, Provider } from "@/control-plane/schema";
import { exactRupees, typedRupees } from "@/words/numbers";
import { day } from "@/words/times";

type Rights = { mayManage: boolean; mayPrice: boolean };

/** The companies whose models we use. Only for the Platform team. */
export function Providers({ providers, ...rights }: { providers: Provider[] } & Rights) {
  return providers.map((provider) => (
    <Card
      key={provider.id}
      title={provider.name}
      about={
        <>
          <code className="text-xs break-all">{provider.base_url}</code>{" "}
          {provider.is_test && <Badge>only for teams of tests</Badge>}{" "}
          {!provider.enabled && <Badge tone="warning">switched off</Badge>}{" "}
          <span className="block text-xs">
            {provider.credential ? `Its key is in the setting ${provider.credential}.` : "It needs no key."}
          </span>
        </>
      }
      isFlush
      actions={
        rights.mayManage && (
          <FormDialog
            open={provider.enabled ? "Switch off" : "Switch on"}
            of={provider.name}
            look={provider.enabled ? "danger" : "plain"}
            title={`Switch ${provider.name} ${provider.enabled ? "off" : "on"}?`}
            about={
              provider.enabled
                ? "Within a second, no team can ask its models. Routes go on with their other models."
                : "Within a second, all teams can ask its models again."
            }
            change={switchProvider.bind(null, provider.id, !provider.enabled)}
            submit={provider.enabled ? "Switch off" : "Switch on"}
            isDanger={provider.enabled}
          />
        )
      }
    >
      <ModelTable provider={provider} {...rights} />
    </Card>
  ));
}

function ModelTable({ provider, mayManage, mayPrice }: { provider: Provider } & Rights) {
  return (
    <Table
      label={provider.name}
      columns={[
        "Model",
        "State",
        { name: "Quality", isNumber: true },
        "Price of a million tokens, read and written",
        { name: "Actions", isHidden: true },
      ]}
    >
      {provider.models.map((model) => (
        <Row key={model.id}>
          <Cell>
            <code className="font-medium">{model.name}</code>
            <span className="text-muted block text-xs">{model.upstream_name}</span>
          </Cell>
          <Cell>{model.enabled ? <Badge tone="good">on</Badge> : <Badge tone="warning">off</Badge>}</Cell>
          <Cell isNumber>{model.quality ?? <span className="text-muted">not measured</span>}</Cell>
          <Cell>
            <Prices model={model} />
          </Cell>
          <Cell>
            <div className="flex justify-end gap-1">
              {mayPrice && <PriceDialog model={model} />}
              {mayManage && <ModelDialog model={model} />}
            </div>
          </Cell>
        </Row>
      ))}
    </Table>
  );
}

/** The newest price, and all before it: an old request was paid at the price of its day. */
export function Prices({ model }: { model: ModelOfProvider }) {
  const [newest, ...older] = model.prices;
  if (!newest) return <span className="text-muted">none yet, so nobody can ask it</span>;
  const write = (price: typeof newest) =>
    `${exactRupees(price.input_micro_inr_per_mtok)} and ${exactRupees(price.output_micro_inr_per_mtok)}`;
  return (
    <>
      {write(newest)}
      <span className="text-muted block text-xs">
        <PriceSource source={newest.source_url}>since {day(newest.effective_from)}</PriceSource>
      </span>
      {older.length > 0 && (
        <details className="text-muted text-xs">
          <summary className="w-fit rounded">{older.length} older</summary>
          <ul className="mt-1 grid gap-0.5">
            {older.map((price) => (
              <li key={price.effective_from}>
                {write(price)}, from {day(price.effective_from)}
              </li>
            ))}
          </ul>
        </details>
      )}
    </>
  );
}

export function PriceDialog({ model }: { model: ModelOfProvider }) {
  const newest = model.prices[0];
  return (
    <FormDialog
      open="New price"
      of={model.name}
      isSmall
      title={`A new price for ${model.name}`}
      about="It counts from now on. What was asked before keeps the price of its day."
      change={addPrice.bind(null, model.id)}
      submit="Save"
    >
      <PriceFields input={newest?.input_micro_inr_per_mtok} output={newest?.output_micro_inr_per_mtok} />
      <Field label="Where the provider says so" name="source" type="url" placeholder="https://" required />
    </FormDialog>
  );
}

export function ModelDialog({ model }: { model: ModelOfProvider }) {
  return (
    <FormDialog
      open="Change"
      of={model.name}
      isSmall
      title={`Change ${model.name}`}
      change={changeModel.bind(null, model.id)}
      submit="Save"
    >
      <CheckBox
        label="Switched on"
        name="enabled"
        defaultChecked={model.enabled}
        hint="Off: no team can ask it, and routes go on without it."
      />
      <Field
        label="Quality, from 0 to 1"
        name="quality"
        inputMode="decimal"
        defaultValue={model.quality ?? ""}
        hint="Routes with “Best first” look at it. Empty: not measured yet."
      />
    </FormDialog>
  );
}

export function PriceFields({ input, output }: { input?: number; output?: number }) {
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      <Field
        label="₹ for a million tokens read"
        name="input"
        inputMode="decimal"
        defaultValue={typedRupees(input)}
        required
      />
      <Field
        label="₹ for a million written"
        name="output"
        inputMode="decimal"
        defaultValue={typedRupees(output)}
        required
      />
    </div>
  );
}
