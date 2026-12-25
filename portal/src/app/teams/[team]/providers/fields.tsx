import { CheckBox, Choice, Field, TextArea } from "@/components/field";
import type { KnownModel, ModelInAccount, ProviderAccount, Vendor } from "@/control-plane/schema";
import { count, exactRupees, typedRupees } from "@/words/numbers";
import { DATA_LEVELS, FORMATS, MODEL_KINDS } from "@/words/providers";

/** Where the server is, how it wants to be asked, and what may be sent there. */
export function AddressFields({
  vendor,
  account,
  isService = account?.format === "web_service",
}: {
  vendor?: Vendor;
  account?: ProviderAccount;
  isService?: boolean;
}) {
  const address = account?.base_url ?? vendor?.base_url;
  const format = isService ? "web_service" : (account?.format ?? vendor?.format);
  const formatsOfModels = Object.fromEntries(Object.entries(FORMATS).filter(([name]) => name !== "web_service"));
  return (
    <>
      <Field
        label="Address"
        name="base_url"
        defaultValue={address}
        placeholder={isService ? "https://api.example.com" : "https://models.example.com/v1"}
        hint={
          isService
            ? "What is the same for all calls. It has to be a public address."
            : /[A-Z]{3}/.test(address ?? "") // "https://YOUR-RESOURCE.openai.azure.com"
              ? "Please replace the words in capital letters."
              : "Without /chat/completions at the end. It has to be a public address."
        }
        required
      />
      {vendor || format === "web_service" ? (
        <input type="hidden" name="format" value={format} />
      ) : (
        <Choice label="How it wants to be asked" name="format" defaultValue={format}>
          <Options of={formatsOfModels} />
        </Choice>
      )}
      <DataLevelField chosen={account?.data_level} />
    </>
  );
}

export function DataLevelField({ chosen = "internal" }: { chosen?: ProviderAccount["data_level"] }) {
  return (
    <Choice
      label="The most sensitive data that may be sent there"
      name="data_level"
      defaultValue={chosen}
      hint="Whoever approves the account sees it, and so does everybody who uses its models."
    >
      {Object.entries(DATA_LEVELS).map(([level, { about }]) => (
        <option key={level} value={level}>
          {about}
        </option>
      ))}
    </Choice>
  );
}

export function KeyField({ hint }: { hint: string }) {
  return <Field label="Key" name="credential" type="password" autoComplete="new-password" hint={hint} />;
}

export function HeadersField({ hint }: { hint: string }) {
  return (
    <TextArea
      label="More headers"
      name="headers"
      rows={2}
      placeholder="X-Team: food"
      autoComplete="off"
      spellCheck={false}
      hint={hint}
    />
  );
}

/** Models of a known provider to tick, with their prices, so that nobody has to look them up. */
export function KnownModelFields({ models, rate }: { models: KnownModel[]; rate: number }) {
  const inRupees = (dollars: string) => exactRupees(Math.round(Number(dollars) * rate * 1_000_000));
  return (
    <fieldset className="grid gap-2">
      <legend className="mb-1.5 font-medium">Models</legend>
      <div className="border-line grid max-h-80 gap-2.5 overflow-y-auto rounded-lg border p-3">
        {models.map((model) => (
          <CheckBox
            key={model.name}
            label={model.name}
            name="known_models"
            value={model.name}
            hint={
              `${MODEL_KINDS[model.kind].name}, up to ${count(model.context_window)} tokens. ` +
              `A million read: ${inRupees(model.input_usd)}, written: ${inRupees(model.output_usd)}`
            }
          />
        ))}
      </div>
    </fieldset>
  );
}

const METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE"];

/** One call of a web service. Nothing else of it can be reached. */
export function CallFields({ account, model }: { account: string; model?: ModelInAccount }) {
  const [method = "POST", path] = model?.upstream_name.split(" ") ?? [];
  return (
    <>
      <input type="hidden" name="kind" value="service" />
      {!model && (
        <Field
          label="Name"
          name="name"
          placeholder="search"
          pattern="[a-z0-9]([a-z0-9._:\-]*[a-z0-9])?"
          title="Small letters and digits, and between them . _ : and -"
          maxLength={80}
          hint={`Callers write ${account}/ in front of it.`}
          required
        />
      )}
      <div className="grid gap-4 sm:grid-cols-[8rem_1fr]">
        <Choice label="Method" name="method" defaultValue={method}>
          {METHODS.map((one) => (
            <option key={one}>{one}</option>
          ))}
        </Choice>
        <Field
          label="Path"
          name="path"
          defaultValue={path}
          placeholder="/search"
          pattern="/[^ ?#]*"
          title="It begins with / and has no space, ? or #"
          hint="It follows the address of the account. With / at the end, everything below it is allowed too."
          required
        />
      </div>
      <CallPriceField price={model?.prices[0]} />
      <SourceField price={model?.prices[0]} hint="Empty for a service of our own." />
    </>
  );
}

export function CallPriceField({ price }: { price?: ModelInAccount["prices"][number] }) {
  return (
    <Field
      label="₹ for one call"
      name="call"
      inputMode="decimal"
      defaultValue={typedRupees(price?.call_micro_inr)}
      hint="It counts in the budget of whoever calls. A call that the service refuses costs nothing."
      required
    />
  );
}

function SourceField({ price, hint }: { price?: ModelInAccount["prices"][number]; hint: string }) {
  return (
    <Field
      label="Where the price is written"
      name="source"
      type="url"
      defaultValue={price?.source_url.startsWith("https://") ? price.source_url : ""}
      hint={hint}
    />
  );
}

/** Everything about a model that nobody knows yet. Without a model: a new one, which gets a name. */
export function ModelFields({ account, model }: { account: string; model?: ModelInAccount }) {
  const price = model?.prices[0];
  return (
    <>
      {!model && (
        <Field
          label="Name"
          name="name"
          placeholder="llama-4-scout"
          pattern="[a-z0-9]([a-z0-9._:\-]*[a-z0-9])?"
          title="Small letters and digits, and between them . _ : and -"
          maxLength={80}
          hint={`Callers write ${account}/ in front of it.`}
          required
        />
      )}
      <Choice label="What it does" name="kind" defaultValue={model?.kind}>
        {Object.entries(MODEL_KINDS)
          .filter(([kind]) => kind !== "service")
          .map(([kind, { about }]) => (
            <option key={kind} value={kind}>
              {about}
            </option>
          ))}
      </Choice>
      <Field
        label="Its name on that server"
        name="upstream_name"
        defaultValue={model?.upstream_name}
        placeholder="meta-llama/llama-4-scout"
        required
      />
      <Field
        label="Longest input, in tokens"
        name="context_window"
        inputMode="numeric"
        defaultValue={model?.context_window}
        placeholder="131072"
        required
      />
      <PriceFields price={price} />
      <SourceField price={price} hint="Empty for a server of our own." />
      <div className="grid gap-2">
        <CheckBox label="It can use tools" name="supports_tools" defaultChecked={model?.supports_tools} />
        <CheckBox
          label="It can answer in a given JSON form"
          name="supports_json_schema"
          defaultChecked={model?.supports_json_schema}
        />
      </div>
    </>
  );
}

export function PriceFields({ price }: { price?: ModelInAccount["prices"][number] }) {
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      <Field
        label="₹ for a million tokens read"
        name="input"
        inputMode="decimal"
        defaultValue={typedRupees(price?.input_micro_inr_per_mtok)}
        required
      />
      <Field
        label="₹ for a million written"
        name="output"
        inputMode="decimal"
        defaultValue={typedRupees(price?.output_micro_inr_per_mtok)}
        required
      />
      <Field
        label="₹ for a million read again"
        name="cache_read"
        inputMode="decimal"
        defaultValue={typedRupees(price?.cache_read_micro_inr_per_mtok)}
        hint="What the provider still knows from an earlier question. Empty: no discount."
      />
      <Field
        label="₹ for a million remembered"
        name="cache_write"
        inputMode="decimal"
        defaultValue={typedRupees(price?.cache_write_micro_inr_per_mtok)}
        hint="What it writes down for a later one. Empty: the same as read."
      />
    </div>
  );
}

function Options({ of: names }: { of: Record<string, string> }) {
  return Object.entries(names).map(([value, name]) => (
    <option key={value} value={value}>
      {name}
    </option>
  ));
}
