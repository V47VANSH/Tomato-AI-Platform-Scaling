import type { Metadata } from "next";

import { Ask } from "@/app/teams/[team]/access/ask";
import { type Choosable, WhoMayUseIt } from "@/app/teams/[team]/things/[thing]/who-may-use-it";
import { Badge } from "@/components/badge";
import { ButtonLink } from "@/components/button";
import { PageHead } from "@/components/page-head";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, Rights } from "@/control-plane/frame";
import type { Thing } from "@/control-plane/schema";
import { THINGS, until, whyMine } from "@/words/things";

export const metadata: Metadata = { title: "Access" };

type Address = { params: Promise<{ team: string; thing: string }> };

/** One thing, of whatever kind: what it is, and who may use it. */
export default async function ThingPage({ params }: Address) {
  const { team, thing: thing_id } = await params;
  const api = await controlPlane();
  const [{ permissions }, list, applications] = await Promise.all([
    readFrame(team),
    look(api.GET("/api/teams/{team_id}/things/{thing_id}/access", { params: { path: { team_id: team, thing_id } } })),
    look(api.GET("/api/teams/{team_id}/applications", { params: { path: { team_id: team } } })),
  ]);
  const { thing } = list;
  const mayGive = new Rights(permissions).has("access.manage");
  return (
    <>
      <PageHead
        title={thing.name}
        about={
          <>
            {THINGS[thing.kind].one}
            {thing.box && ` of ${thing.box}`}, {thing.is_ours ? "belongs to this team" : `belongs to ${thing.owner}`}{" "}
            <State of={thing} />
          </>
        }
        actions={
          <>
            {!thing.is_mine && !thing.is_asked_for && <Ask team={team} thing={thing} applications={applications} />}
            {(thing.kind === "tool" || thing.kind === "tool_server") && (
              <ButtonLink href={`/teams/${team}/tools`}>All tools</ButtonLink>
            )}
            {thing.is_mine && (thing.kind === "model" || thing.kind === "route") && (
              <ButtonLink href={`/teams/${team}/playground?model=${encodeURIComponent(thing.name)}`}>Try it</ButtonLink>
            )}
          </>
        }
      />
      <WhoMayUseIt
        team={team}
        list={list}
        mayGive={mayGive || thing.may_manage}
        choosable={mayGive || thing.may_manage ? await readChoosable(team, thing, mayGive) : null}
      />
    </>
  );
}

function State({ of: thing }: { of: Thing }) {
  return (
    <span className="ml-1 inline-flex flex-wrap gap-1">
      {!thing.is_on && <Badge tone="warning">switched off</Badge>}
      {!thing.is_approved && <Badge tone="info">not approved yet, only for this team</Badge>}
      {thing.is_mine ? (
        <Badge tone="good">
          you may use it {until(thing.mine_until)}: {whyMine(thing).toLowerCase()}
        </Badge>
      ) : (
        <Badge>{thing.is_asked_for ? "you asked for it" : "you may not use it"}</Badge>
      )}
    </span>
  );
}

/** Everybody to whom it could be given. Only whoever decides about all access may name other teams. */
async function readChoosable(team: string, thing: Thing, mayGive: boolean): Promise<Choosable> {
  const api = await controlPlane();
  const path = { params: { path: { team_id: team } } };
  const [roles, people, applications, teams] = await Promise.all([
    look(api.GET("/api/teams/{team_id}/roles", path)),
    look(api.GET("/api/teams/{team_id}/members", path)),
    look(api.GET("/api/teams/{team_id}/applications", path)),
    thing.is_ours && mayGive ? look(api.GET("/api/teams/{team_id}/other-teams", path)) : null,
  ]);
  return { roles, people, applications, teams };
}
