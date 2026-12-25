import type { May } from "@/app/teams/[team]/providers/[account]/account-actions";
import { addKnownModels, addPrice, saveModel, switchModel } from "@/app/teams/[team]/providers/actions";
import { KnownModelFields, ModelFields, PriceFields } from "@/app/teams/[team]/providers/fields";
import { Badge } from "@/components/badge";
import { Card } from "@/components/card";
import { FormDialog } from "@/components/dialog";
import { CheckBox, Field } from "@/components/field";
import type { Change } from "@/components/form";
import { NothingHere } from "@/components/nothing-here";
import { CachePrice } from "@/components/cache-price";
import { PriceSource } from "@/components/price-source";
import { Cell, Row, Table } from "@/components/table";
import type { ModelInAccount, ProviderAccount, Vendor } from "@/control-plane/schema";
import { count, exactRupees } from "@/words/numbers";
import { MODEL_KINDS } from "@/words/providers";
import { day } from "@/words/times";

type Parts = { account: ProviderAccount; vendor?: Vendor; rate: number; may: May };

export function ModelsOfAccount({ account, vendor, rate, may }: Parts) {
  const path = { team_id: account.team_id, account_id: account.id };
  const isHere = new Set(account.models.map((model) => model.name)); // "groq-refunds/gpt-oss-120b"
  const missing = vendor?.models.filter((model) => !isHere.has(`${account.name}/${model.name}`)) ?? [];
  return (
    <Card
      title="Models"
      about="Callers write the whole name. A model that is added later waits for an approval of its own."
      isFlush
      actions={
        may.prepare && (
          <>
            {missing.length > 0 && (
              <FormDialog
                open="Add known models"
                title={`More models of ${account.name}`}
                change={addKnownModels.bind(null, path)}
                submit="Add"
              >
                <KnownModelFields models={missing} rate={rate} />
              </FormDialog>
            )}
            <FormDialog
              open="Describe a model"
              title="A model that is not on the list"
              change={saveModel.bind(null, path, null)}
              submit="Add"
            >
              <ModelFields account={account.name} />
            </FormDialog>
          </>
        )
      }
    >
      {account.models.length === 0 ? (
        <NothingHere title="No model yet">An account without models can be used for nothing.</NothingHere>
      ) : (
        <Table
          label="Models"
          columns={[
            "Model",
            "State",
            "Kind",
            { name: "Longest input", isNumber: true },
            { name: "Quality", isNumber: true },
            "Price of a million tokens, read and written",
            { name: "Actions", isHidden: true },
          ]}
        >
          {account.models.map((model) => (
            <Row key={model.id}>
              <Cell>
                <code className="font-medium">{model.name}</code>
                <span className="text-muted block text-xs">{model.upstream_name}</span>
              </Cell>
              <Cell>
                <ModelState model={model} />
              </Cell>
              <Cell>{MODEL_KINDS[model.kind].name}</Cell>
              <Cell isNumber>{count(model.context_window)}</Cell>
              <Cell isNumber>{model.quality ?? <span className="text-muted">not measured</span>}</Cell>
              <Cell>
                <Prices model={model} />
              </Cell>
              <Cell>
                <div className="flex justify-end gap-1">
                  {may.prepare && !model.is_approved && (
                    <FormDialog
                      open="Change"
                      of={model.name}
                      isSmall
                      title={`Change ${model.name}`}
                      change={saveModel.bind(null, path, model.id)}
                      submit="Save"
                    >
                      <ModelFields account={account.name} model={model} />
                    </FormDialog>
                  )}
                  {may.price && model.is_approved && <PriceDialog model={model} />}
                  {may.manage && model.is_approved && (
                    <SwitchDialog model={model} change={switchModel.bind(null, path, model.id)} />
                  )}
                </div>
              </Cell>
            </Row>
          ))}
        </Table>
      )}
    </Card>
  );
}

function ModelState({ model }: { model: ModelInAccount }) {
  if (!model.is_approved) return model.enabled ? <Badge>not approved yet</Badge> : <Badge tone="bad">refused</Badge>;
  return model.enabled ? <Badge tone="good">on</Badge> : <Badge tone="warning">switched off</Badge>;
}

/** The newest price, and all before it: an old request was paid at the price of its day. */
function Prices({ model }: { model: ModelInAccount }) {
  const [newest, ...older] = model.prices;
  if (!newest) return <span className="text-muted">none yet, so nobody can ask it</span>;
  const write = (price: typeof newest) =>
    `${exactRupees(price.input_micro_inr_per_mtok)} and ${exactRupees(price.output_micro_inr_per_mtok)}`;
  return (
    <>
      {write(newest)}
      <CachePrice price={newest} />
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

function PriceDialog({ model }: { model: ModelInAccount }) {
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
      <PriceFields price={newest} />
      <Field label="Where the provider says so" name="source" type="url" placeholder="https://" required />
    </FormDialog>
  );
}

function SwitchDialog({ model, change }: { model: ModelInAccount; change: Change }) {
  return (
    <FormDialog open="Change" of={model.name} isSmall title={`Change ${model.name}`} change={change} submit="Save">
      <CheckBox
        label="Switched on"
        name="enabled"
        defaultChecked={model.enabled}
        hint="Off: nobody can ask it, and routes go on without it."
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
