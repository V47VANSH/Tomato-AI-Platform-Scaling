"use client";

import { LoaderCircle } from "lucide-react";
import Link from "next/link";
import { startTransition, useActionState } from "react";

import { type Tried, tryChecks } from "@/app/teams/[team]/guardrails/try-checks";
import { Button } from "@/components/button";
import { Card } from "@/components/card";
import { Choice } from "@/components/field";
import { Notice } from "@/components/notice";
import { describeKinds } from "@/words/checks";
import type { TrialResult } from "@/words/trial";

type Parts = { team: string; groups: { id: string; name: string }[] };

/** "What would it have done?" Somebody can see that before a group changes anything. */
export function TryGroup({ team, groups }: Parts) {
  const [result, send, isTrying] = useActionState<Tried, FormData>(tryChecks.bind(null, team), null);
  return (
    <Card
      title="Try a group on past requests"
      about="It looks at the newest 500 requests of this team, and changes nothing. That you did it stands in the audit log."
    >
      <form
        method="post"
        className="flex flex-wrap items-end gap-3"
        onSubmit={(event) => {
          event.preventDefault(); // as in components/form.tsx: what was chosen stays
          const form = new FormData(event.currentTarget);
          startTransition(() => send(form));
        }}
      >
        <Choice label="Group to try" name="group">
          {groups.map(({ id, name }) => (
            <option key={id} value={id}>
              {name}
            </option>
          ))}
        </Choice>
        <Button type="submit" look="main" disabled={isTrying}>
          {isTrying && <LoaderCircle className="size-4 animate-spin" aria-hidden="true" />}
          Try it
        </Button>
      </form>
      <div role="status" className="mt-4 grid gap-3 empty:hidden">
        {result && "problem" in result && <Notice kind="bad">{result.problem}</Notice>}
        {result && "result" in result && <Summary team={team} {...result.result} />}
      </div>
    </Card>
  );
}

function Summary({ team, requests, refused, changed, noted, lines, notTried }: TrialResult & { team: string }) {
  if (requests === 0) return <p>This team has no requests yet whose text was kept.</p>;
  return (
    <>
      <p>
        Of {requests} requests it would have refused <strong>{refused}</strong>, changed <strong>{changed}</strong> and
        written down <strong>{noted}</strong> more.
      </p>
      {lines.length > 0 && (
        <ul className="grid gap-1.5" aria-label="What it found">
          {lines.map(({ what, count, example }) => (
            <li key={what}>
              {count} × {what}{" "}
              <Link href={`/teams/${team}/traces/${example}`} prefetch={false} className="underline">
                an example
              </Link>
            </li>
          ))}
        </ul>
      )}
      {notTried.length > 0 && (
        <p className="text-muted text-xs">
          Not tried: {describeKinds(notTried)}. They ask somebody else, or look at labels. Use “Only watch” for them.
        </p>
      )}
      <p className="text-muted text-xs">
        Keys and personal data were taken out before the texts were kept. Their signs, like [SECRET], are counted.
      </p>
    </>
  );
}
