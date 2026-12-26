import Form from "next/form";
import Link from "next/link";

import { Button, buttonLook } from "@/components/button";
import { Choice, Field } from "@/components/field";
import { readText, type Search, withSearch } from "@/words/address";

const NAMES = ["only", "model", "route", "application", "slower_than_ms", "conversation"];

/** A form that only changes the address. So a search can be sent to a colleague as a link. */
export function Filters({ team, search }: { team: string; search: Search }) {
  const path = `/teams/${team}/traces`;
  const isFiltered = NAMES.some((name) => readText(search[name]));
  const nothing = Object.fromEntries([...NAMES, "older_time", "older_id"].map((name) => [name, undefined]));
  return (
    // The key: when a link has changed the address, the fields show the new values.
    <Form key={JSON.stringify(search)} action={path} className="grid items-end gap-3 sm:grid-cols-3 xl:grid-cols-6">
      {["span", "tests", "conversation"].map((name) => {
        const value = readText(search[name]);
        return value && <input key={name} type="hidden" name={name} value={value} />;
      })}
      <Choice label="Show" name="only" defaultValue={readText(search.only)}>
        <option value="">Everything</option>
        <option value="errors">Failed, by us or a provider</option>
        <option value="refused">Refused by a rule</option>
        <option value="fallbacks">Needed a second model</option>
        <option value="cache_hits">From the cache</option>
      </Choice>
      <Field label="Model that answered" name="model" defaultValue={readText(search.model)} />
      <Field label="Virtual model" name="route" defaultValue={readText(search.route)} />
      <Field label="Application" name="application" defaultValue={readText(search.application)} />
      <Field
        label="Slower than, in ms"
        name="slower_than_ms"
        type="number"
        min={1}
        max={10_000_000}
        defaultValue={readText(search.slower_than_ms)}
      />
      <div className="flex gap-2">
        <Button type="submit" look="main" className="flex-1">
          Search
        </Button>
        {isFiltered && (
          <Link href={withSearch(path, search, nothing)} prefetch={false} className={buttonLook("quiet")}>
            Clear
          </Link>
        )}
      </div>
    </Form>
  );
}
