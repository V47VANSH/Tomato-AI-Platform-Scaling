import type { Metadata } from "next";
import Link from "next/link";

import { addServer } from "@/app/teams/[team]/tools/actions";
import { DescriptionField, DocumentField, NameField, ServerFields } from "@/app/teams/[team]/tools/fields";
import type { TeamPage } from "@/app/teams/[team]/layout";
import { ButtonLink } from "@/components/button";
import { Card } from "@/components/card";
import { Form } from "@/components/form";
import { NoRight } from "@/components/no-right";
import { PageHead } from "@/components/page-head";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { readFrame, Rights } from "@/control-plane/frame";
import type { KnownServer, Team } from "@/control-plane/schema";

export const metadata: Metadata = { title: "New tool server" };

type Address = TeamPage & { searchParams: Promise<{ kind?: string }> };

const ANOTHER = "another";
const WEB_SERVICE = "web-service";

/** First somebody chooses the server, and then the form knows its address. */
export default async function NewToolServerPage({ params, searchParams }: Address) {
  const { team: id } = await params;
  const { kind } = await searchParams;
  const api = await controlPlane();
  const [{ team, permissions }, known] = await Promise.all([
    readFrame(id),
    look(api.GET("/api/teams/{team_id}/known-tool-servers", { params: { path: { team_id: id } } })),
  ]);
  if (!new Rights(permissions).has("tools.prepare"))
    return <NoRight needed="Add tool servers, choose and describe their tools, and ask for their approval" />;
  const server = known.find((one) => one.id === kind);
  if (!server && kind !== ANOTHER && kind !== WEB_SERVICE)
    return <ChooseServer team={id} known={known.filter((one) => one.sign_in !== "person")} />;
  return <ServerForm team={team} known={server} isService={kind === WEB_SERVICE} />;
}

function ChooseServer({ team, known }: { team: string; known: KnownServer[] }) {
  const choices = [
    { id: ANOTHER, name: "Another server", about: "One of our own, or of a company that is not here. It speaks MCP" },
    { id: WEB_SERVICE, name: "A web service", about: "It knows nothing about tools, and has an OpenAPI document" },
    ...known,
  ];
  return (
    <>
      <PageHead title="New tool server" about="What should models be able to use?" />
      <ul className="grid grid-cols-[repeat(auto-fill,minmax(15rem,1fr))] gap-3">
        {choices.map(({ id, name, about }) => (
          <li key={id}>
            <Link
              href={`/teams/${team}/tools/new?kind=${id}`}
              prefetch={false}
              className="border-line bg-surface hover:border-accent block h-full rounded-xl border px-4 py-3"
            >
              <span className="font-medium">{name}</span>
              <span className="text-muted block text-xs">{about}</span>
            </Link>
          </li>
        ))}
      </ul>
    </>
  );
}

function ServerForm({ team, known, isService }: { team: Team; known?: KnownServer; isService: boolean }) {
  return (
    <>
      <PageHead
        title={known ? `New tool server: ${known.name}` : isService ? "A web service as tools" : "New tool server"}
        about={
          isService
            ? "Each address in its document becomes a tool. Then you choose which ones are on, and somebody of the Platform team approves them."
            : "We ask it for its tools. Then you choose which ones are on, and somebody of the Platform team approves them."
        }
        actions={<ButtonLink href={`/teams/${team.id}/tools/new`}>Something else</ButtonLink>}
      />
      <Card>
        <div className="max-w-2xl">
          <Form change={addServer.bind(null, team.id)} submit="Add the server">
            <NameField inFront={team.is_platform ? "" : `${team.slug}-`} name={known?.id} placeholder="order-system" />
            <DescriptionField text={known?.about} />
            {isService && <DocumentField />}
            <ServerFields known={known} isService={isService} />
          </Form>
          {known && (
            <p className="text-muted mt-3 text-xs">
              <a href={known.page} target="_blank" rel="noreferrer" className="underline underline-offset-2">
                What {known.name} says about it
              </a>
            </p>
          )}
        </div>
      </Card>
    </>
  );
}
