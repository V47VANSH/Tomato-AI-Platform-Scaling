import type { Metadata } from "next";
import Link from "next/link";

import { emptyCache, saveCache } from "@/app/teams/[team]/cache/actions";
import type { TeamPage } from "@/app/teams/[team]/layout";
import { Card } from "@/components/card";
import { FormDialog } from "@/components/dialog";
import { Facts } from "@/components/facts";
import { CheckBox, Choice } from "@/components/field";
import { Notice } from "@/components/notice";
import { PageHead } from "@/components/page-head";
import { SavedForm } from "@/components/saved-form";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, Rights } from "@/control-plane/frame";
import { count, share } from "@/words/numbers";

export const metadata: Metadata = { title: "Cache" };

const HOW_LONG: [number, string][] = [
  [300, "5 minutes"],
  [3600, "1 hour"],
  [21_600, "6 hours"],
  [86_400, "1 day"],
  [604_800, "7 days"],
];

const HOW_ALIKE: [number, string][] = [
  [0.85, "a little alike (0.85): more answers from the cache"],
  [0.9, "alike (0.90): the usual choice"],
  [0.95, "very much alike (0.95): only nearly the same words"],
];

export default async function CachePage({ params }: TeamPage) {
  const { team: id } = await params;
  const path = { params: { path: { team_id: id } } };
  const [{ permissions }, cache] = await Promise.all([
    readFrame(id),
    look((await controlPlane()).GET("/api/teams/{team_id}/cache", path)),
  ]);
  const mayEdit = new Rights(permissions).has("cache.edit");
  const { policy, entries, text_days, last_days } = cache;
  const hits = last_days.same_words + last_days.other_words;
  return (
    <>
      <PageHead
        title="Cache"
        about="Whoever asks what somebody of your team has asked before gets the same answer again, at once and without a cost."
      />
      {text_days === 0 && (
        <Notice kind="warning">
          Your team keeps no texts, so there is nothing to answer from. You can change this on{" "}
          <Link href={`/teams/${id}/kept`} prefetch={false} className="underline">
            Data retention
          </Link>
          .
        </Notice>
      )}
      <Card
        title="Rules"
        about="Two questions with other words count as the same only if a second, small model of ours is sure of it. It runs here, and nothing leaves the platform for it."
      >
        <SavedForm change={saveCache.bind(null, id)} submit="Save" mayEdit={mayEdit}>
          <CheckBox label="Use the cache" name="enabled" defaultChecked={policy.enabled} />
          <Choice
            label="An answer is used for"
            name="ttl_seconds"
            defaultValue={policy.ttl_seconds}
            hint="Never longer than your team keeps texts."
          >
            <Options known={HOW_LONG} now={policy.ttl_seconds} name={(seconds) => `${seconds} seconds`} />
          </Choice>
          <Choice
            label="Before the small model is asked, two questions must be"
            name="similarity_threshold"
            defaultValue={policy.similarity_threshold}
          >
            <Options known={HOW_ALIKE} now={policy.similarity_threshold} name={(alike) => alike.toFixed(2)} />
          </Choice>
        </SavedForm>
      </Card>
      <Card
        title="In the last 7 days"
        actions={
          mayEdit && (
            <FormDialog
              open="Empty the cache"
              isSmall
              title="Empty the cache"
              about="Every question goes to a model again. Do this when the answers have become wrong, such as after a new price list."
              change={emptyCache.bind(null, id)}
              submit="Empty it"
            />
          )
        }
      >
        <Facts
          facts={[
            [
              "Answered from the cache",
              `${count(hits)} of ${count(hits + last_days.misses)} (${share(hits, hits + last_days.misses)})`,
            ],
            ["The same question, or only more polite", count(last_days.same_words)],
            ["The same question in other words", count(last_days.other_words)],
            ["Requests that cannot use the cache", count(last_days.not_asked)],
            ["Answers that are kept now", count(entries)],
          ]}
        />
      </Card>
      <Card title="What never comes from the cache" about="The same for all teams.">
        <ul className="list-disc space-y-1 pl-5">
          <li>Questions with other numbers: order 1042 never gets the answer of order 1043.</li>
          <li>Questions with personal data or secrets, and those about the caller, such as “Where is my order?”.</li>
          <li>Requests with tools, knowledge or pictures, and everything that agents ask.</li>
          <li>Requests with a temperature above 0.3: they want another answer each time.</li>
          <li>Virtual models whose answers are personal, and applications that keep no texts.</li>
          <li>
            Requests with the header <code>X-Tomato-Cache: bypass</code>.
          </li>
        </ul>
      </Card>
    </>
  );
}

type OptionsParts = { known: [number, string][]; now: number; name: (value: number) => string };

/** The usual choices, and also what was chosen through the API. */
function Options({ known, now, name }: OptionsParts) {
  const all = known.some(([value]) => value === now) ? known : [...known, [now, name(now)] as const];
  return all.map(([value, words]) => (
    <option key={value} value={value}>
      {words}
    </option>
  ));
}
