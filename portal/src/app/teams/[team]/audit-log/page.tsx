import type { Metadata } from "next";
import Form from "next/form";
import Link from "next/link";

import { Entries } from "@/app/teams/[team]/audit-log/entries";
import type { TeamPage } from "@/app/teams/[team]/layout";
import { Button, buttonLook } from "@/components/button";
import { Card } from "@/components/card";
import { Choices } from "@/components/choices";
import { DownloadLink } from "@/components/download-link";
import { Choice } from "@/components/field";
import { NothingHere } from "@/components/nothing-here";
import { Notice } from "@/components/notice";
import { PageHead } from "@/components/page-head";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, readPlatformRights } from "@/control-plane/frame";
import type { Check, Page } from "@/control-plane/schema";
import { oneOf, readText, type Search, withSearch } from "@/words/address";
import { KINDS_OF_A_TEAM, KINDS_OF_THE_PLATFORM } from "@/words/audit";

export const metadata: Metadata = { title: "Audit log" };

export default async function AuditLogPage({ params, searchParams }: TeamPage & { searchParams: Promise<Search> }) {
  const [{ team: id }, search] = [await params, await searchParams];
  const [{ team }, platform] = await Promise.all([readFrame(id), readPlatformRights()]);
  const hasTwo = team.is_platform && platform.has("platform.settings.read");
  const isOfPlatform = hasTwo && search.of !== "team";
  const kinds = isOfPlatform ? KINDS_OF_THE_PLATFORM : KINDS_OF_A_TEAM;
  const [page, people, check] = await Promise.all([
    readPage(id, isOfPlatform, search, kinds),
    readPeople(id, isOfPlatform),
    search.check === "1" ? readCheck(id, isOfPlatform) : null,
  ]);

  const path = `/teams/${id}/audit-log`;
  const link = (changes: Record<string, string | undefined>) =>
    withSearch(path, search, { older_than: undefined, check: undefined, ...changes });
  const last = page.entries.at(-1);
  return (
    <>
      <PageHead
        title="Audit log"
        about="Who changed what, and what it was before. Nobody can change or remove an entry without breaking the chain."
        actions={
          <>
            {hasTwo && (
              <Choices
                label="Which log"
                options={[
                  { name: "The whole platform", href: path, isChosen: isOfPlatform },
                  { name: "This team", href: `${path}?of=team`, isChosen: !isOfPlatform },
                ]}
              />
            )}
            <Link href={link({ check: "1" })} prefetch={false} scroll={false} className={buttonLook("plain")}>
              Check the chain
            </Link>
            {!isOfPlatform && <DownloadLink href={`/teams/${id}/downloads/audit-log`} />}
          </>
        }
      />
      {check && <Result check={check} />}
      <Form key={JSON.stringify(search)} action={path} className="flex flex-wrap items-end gap-3">
        {hasTwo && !isOfPlatform && <input type="hidden" name="of" value="team" />}
        <Choice label="About" name="kind" defaultValue={readText(search.kind)}>
          <option value="">Everything</option>
          {Object.entries(kinds).map(([kind, name]) => (
            <option key={kind} value={kind}>
              {name}
            </option>
          ))}
        </Choice>
        <Choice label="Done by" name="actor" defaultValue={readText(search.actor)}>
          <option value="">Everybody</option>
          {people.map((person) => (
            <option key={person.id} value={person.id}>
              {person.name}
            </option>
          ))}
        </Choice>
        <Button type="submit">Search</Button>
      </Form>
      <Card isFlush>
        {page.entries.length === 0 ? (
          <NothingHere title="No entry fits" />
        ) : (
          <Entries entries={page.entries} team={isOfPlatform ? null : id} />
        )}
      </Card>
      {(page.has_more || search.older_than) && (
        <nav aria-label="More entries" className="flex justify-between gap-2">
          {search.older_than ? (
            <Link href={link({})} prefetch={false} className={buttonLook("plain")}>
              Back to the newest
            </Link>
          ) : (
            <span />
          )}
          {page.has_more && last && (
            <Link href={link({ older_than: String(last.id) })} prefetch={false} className={buttonLook("plain")}>
              Older entries
            </Link>
          )}
        </nav>
      )}
    </>
  );
}

function Result({ check: { entries, first_broken } }: { check: Check }) {
  if (first_broken === null) {
    return (
      <Notice>
        Checked {entries.toLocaleString("en-US")} {entries === 1 ? "entry" : "entries"}: none was changed or removed.
      </Notice>
    );
  }
  return (
    <Notice kind="bad">
      Entry {first_broken} was changed, or the one before it is gone. Everything from there on cannot be trusted.
    </Notice>
  );
}

async function readPage(team: string, isOfPlatform: boolean, search: Search, kinds: object): Promise<Page> {
  const older = Number(readText(search.older_than));
  const query = {
    older_than: Number.isSafeInteger(older) && older > 0 ? older : undefined,
    kind: oneOf(search.kind, ["", ...Object.keys(kinds)]) || undefined,
    actor: readText(search.actor),
  };
  const api = await controlPlane();
  if (isOfPlatform) return look(api.GET("/api/platform/audit-log", { params: { query } }));
  return look(api.GET("/api/teams/{team_id}/audit-log", { params: { path: { team_id: team }, query } }));
}

async function readPeople(team: string, isOfPlatform: boolean): Promise<{ id: string; name: string }[]> {
  const api = await controlPlane();
  if (isOfPlatform) return look(api.GET("/api/platform/accounts"));
  return look(api.GET("/api/teams/{team_id}/members", { params: { path: { team_id: team } } }));
}

async function readCheck(team: string, isOfPlatform: boolean): Promise<Check> {
  const api = await controlPlane();
  if (isOfPlatform) return look(api.GET("/api/platform/audit-log/check"));
  return look(api.GET("/api/teams/{team_id}/audit-log/check", { params: { path: { team_id: team } } }));
}
