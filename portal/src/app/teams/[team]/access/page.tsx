import type { Metadata } from "next";

import { MyThings, OtherThings } from "@/app/teams/[team]/access/things";
import { MyLimits } from "@/app/teams/[team]/access/my-limits";
import type { TeamPage } from "@/app/teams/[team]/layout";
import { Card } from "@/components/card";
import { Choices } from "@/components/choices";
import { NothingHere } from "@/components/nothing-here";
import { PageHead } from "@/components/page-head";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readText, type Search, withSearch } from "@/words/address";
import { THINGS } from "@/words/things";

export const metadata: Metadata = { title: "My access" };

export default async function AccessPage({ params, searchParams }: TeamPage & { searchParams: Promise<Search> }) {
  const [{ team }, search] = [await params, await searchParams];
  const api = await controlPlane();
  const path = { params: { path: { team_id: team } } };
  const [things, applications, limits] = await Promise.all([
    look(api.GET("/api/teams/{team_id}/things", path)),
    look(api.GET("/api/teams/{team_id}/applications", path)),
    look(api.GET("/api/teams/{team_id}/my-limits", path)),
  ]);
  const kind = readText(search.kind);
  const shown = things.filter((thing) => !kind || thing.kind === kind);
  const mine = shown.filter((thing) => thing.is_mine);
  const others = shown.filter((thing) => !thing.is_mine);
  return (
    <>
      <PageHead
        title="My access"
        about="Everything that you may use in this team, and what you can ask for. A role says what you may do, and this list what you may do it with."
      />
      {limits.length > 0 && <MyLimits limits={limits} />}
      <Choices
        label="What to show"
        options={[
          { name: "Everything", href: withSearch("", search, { kind: undefined }) || "?", isChosen: !kind },
          ...Object.entries(THINGS).map(([value, { many }]) => ({
            name: many,
            href: withSearch("", search, { kind: value }),
            isChosen: value === kind,
          })),
        ]}
      />
      <Card title="What you may use" isFlush>
        {mine.length > 0 ? <MyThings team={team} things={mine} /> : <NothingHere title="Nothing of this kind yet" />}
      </Card>
      {others.length > 0 && (
        <Card
          title="What you can ask for"
          about="Your team knows about it, and it is not for you yet. Somebody who manages it decides, never you yourself."
          isFlush
        >
          <OtherThings team={team} things={others} applications={applications.filter((one) => !one.is_disabled)} />
        </Card>
      )}
    </>
  );
}
