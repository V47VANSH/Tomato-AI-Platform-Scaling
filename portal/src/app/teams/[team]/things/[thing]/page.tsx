import type { Metadata } from "next";

import { Ask } from "@/app/teams/[team]/access/ask";
import { type Choosable, WhoMayUseIt } from "@/app/teams/[team]/things/[thing]/who-may-use-it";
import { Badge } from "@/components/badge";
import { ButtonLink } from "@/components/button";
import { CodeCard } from "@/components/code-card";
import { PageHead } from "@/components/page-head";
import { Usage } from "@/components/usage";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, readPlatformRights, Rights } from "@/control-plane/frame";
import type { Thing } from "@/control-plane/schema";
import { settings } from "@/settings";
import { LANGUAGES, writeCode } from "@/words/snippets";
import { THINGS, until, whyMine } from "@/words/things";

export const metadata: Metadata = { title: "Access" };

type Address = { params: Promise<{ team: string; thing: string }> };

/** One thing, of whatever kind: what it is, and who may use it. */
export default async function ThingPage({ params }: Address) {
  const { team, thing: thing_id } = await params;
  const api = await controlPlane();
  const [{ permissions }, platform, list, applications] = await Promise.all([
    readFrame(team),
    readPlatformRights(),
    look(api.GET("/api/teams/{team_id}/things/{thing_id}/access", { params: { path: { team_id: team, thing_id } } })),
    look(api.GET("/api/teams/{team_id}/applications", { params: { path: { team_id: team } } })),
  ]);
  const { thing } = list;
  const rights = new Rights(permissions);
  const mayGive = rights.has("access.manage");
  const isModel = thing.kind === "model" || thing.kind === "route";
  const seesUsage = rights.has("usage.read") || platform.has("platform.usage.read");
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
            {isModel && (
              <ButtonLink href={`/teams/${team}/${thing.kind}s`}>
                All {THINGS[thing.kind].many.toLowerCase()}
              </ButtonLink>
            )}
            {thing.is_mine && isModel && (
              <ButtonLink href={`/teams/${team}/playground?model=${encodeURIComponent(thing.name)}`}>Try it</ButtonLink>
            )}
          </>
        }
      />
      {isModel && seesUsage && <Usage team={team} by={thing.kind === "route" ? "route" : "model"} name={thing.name} />}
      {isModel && thing.is_mine && (await answersChats(team, thing)) && (
        <CodeCard
          title="Use it in a program"
          about="It speaks the format of OpenAI. The program needs an API key of this team in TOMATO_API_KEY."
          choiceOf="Language"
          versions={codeFor(thing.name)}
        />
      )}
      <WhoMayUseIt
        team={team}
        list={list}
        mayGive={mayGive || thing.may_manage}
        choosable={mayGive || thing.may_manage ? await readChoosable(team, thing, mayGive) : null}
      />
    </>
  );
}

/** Models that only turn texts into numbers, or sort them, are asked in another way. */
async function answersChats(team: string, { id, kind }: Thing): Promise<boolean> {
  const api = await controlPlane();
  const path = { params: { path: { team_id: team } } };
  const all: { id: string; kind: string }[] =
    kind === "route"
      ? await look(api.GET("/api/teams/{team_id}/routes", path))
      : await look(api.GET("/api/teams/{team_id}/models", path));
  return all.find((one) => one.id === id)?.kind === "chat";
}

function codeFor(model: string): Record<string, string> {
  const question = { model, messages: [{ role: "user" as const, content: "Hello!" }] };
  return Object.fromEntries(LANGUAGES.map((name) => [name, writeCode(name, settings.publicGateway, question)]));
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
