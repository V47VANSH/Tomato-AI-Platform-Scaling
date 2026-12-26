import type { May } from "@/app/teams/[team]/providers/[account]/account-actions";
import { addKnownModels, addPrice, saveModel, switchModel } from "@/app/teams/[team]/providers/actions";
import {
  CallFields,
  CallPriceField,
  KnownModelFields,
  ModelFields,
  PriceFields,
} from "@/app/teams/[team]/providers/fields";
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
import { count } from "@/words/numbers";
import { MODEL_KINDS, writePrice } from "@/words/providers";
import { day } from "@/words/times";

type Parts = { account: ProviderAccount; vendor?: Vendor; rate: number; may: May };

export function ModelsOfAccount({ account, vendor, rate, may }: Parts) {
  const path = { team_id: account.team_id, account_id: account.id };
  const isHere = new Set(account.models.map((model) => model.name)); // "groq-refunds/gpt-oss-120b"
  const isService = account.format === "web_service";
  const Fields = isService ? CallFields : ModelFields;
  const missing = vendor?.models.filter((model) => !isHere.has(`${account.name}/${model.name}`)) ?? [];
  return (
    <Card
      title={isService ? "Calls" : "Models"}
      about={`Callers write the whole name. ${isService ? "Nothing else of this service can be called. One" : "A model"} that is added later waits for an approval of its own.`}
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
              open={isService ? "Add a call" : "Describe a model"}
              title={isService ? "A call that others may send" : "A model that is not on the list"}
              change={saveModel.bind(null, path, null)}
              submit="Add"
            >
              <Fields account={account.name} />
            </FormDialog>
          </>
        )
      }
    >
      {account.models.length === 0 ? (
        <NothingHere title={isService ? "No call yet" : "No model yet"}>
          So far, this account can be used for nothing.
        </NothingHere>
      ) : (
        <Table
          label={isService ? "Calls" : "Models"}
          columns={[
            isService ? "Call" : "Model",
            "State",
            "Kind",
            { name: "Longest input", isNumber: true },
            { name: "Quality", isNumber: true },
            isService ? "Price" : "Price of a million tokens, read and written",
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
                <ModelState model={model} /> {model.is_slow && <Badge tone="warning">slow</Badge>}
              </Cell>
              <Cell>{MODEL_KINDS[model.kind].name}</Cell>
              <Cell isNumber>{isService ? "–" : count(model.context_window)}</Cell>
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
                      <Fields account={account.name} model={model} />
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
  const write = (price: typeof newest) => writePrice(model.kind, price);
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
      {model.kind === "service" ? <CallPriceField price={newest} /> : <PriceFields price={newest} />}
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
        hint="Off: nobody can ask it, and virtual models go on without it."
      />
      <Field
        label="Quality, from 0 to 1"
        name="quality"
        inputMode="decimal"
        defaultValue={model.quality ?? ""}
        hint="Virtual models with “Best first” look at it. Empty: not measured yet."
      />
      <CheckBox
        label="Slow"
        name="is_slow"
        defaultChecked={model.is_slow}
        hint="Only a note for whoever chooses a model. Virtual models with “Fastest first” measure by themselves."
      />
    </FormDialog>
  );
}
