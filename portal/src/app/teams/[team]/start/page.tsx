import type { Metadata } from "next";
import Link from "next/link";

import type { TeamPage } from "@/app/teams/[team]/layout";
import { HotPath } from "@/app/teams/[team]/start/hot-path";
import { Card } from "@/components/card";
import { CodeCard } from "@/components/code-card";
import { CopyButton } from "@/components/copy-button";
import { PageHead } from "@/components/page-head";
import { Cell, Row, Table } from "@/components/table";
import { settings } from "@/settings";
import { LANGUAGES, writeCode } from "@/words/snippets";
import { writeSetup } from "@/words/tool-setup";

export const metadata: Metadata = { title: "Gateway docs" };

const FIRST_QUESTION = { model: "auto", messages: [{ role: "user" as const, content: "Hello!" }] };

const ADDRESSES = [
  ["/v1/chat/completions", "Chat, in the format of OpenAI. Streams and tools work too"],
  ["/v1/responses", "Chat, in the newer format of OpenAI"],
  ["/v1/messages", "Chat, in the format of Anthropic, for example for Claude Code"],
  ["/v1/embeddings", "Turns texts into numbers, for a search by meaning"],
  ["/v1/rerank", "Sorts found texts by how well they fit a question"],
  ["/v1/moderations", "Says whether a text is harmful"],
  ["/v1/models", "What this key may use"],
  ["/mcp/NAME", "An MCP server, a virtual MCP server or a knowledge base"],
] as const;

const HEADERS = [
  ["X-Tomato-Session", "A name for one conversation, so that its requests stay together"],
  ["X-Tomato-Labels", "Your own labels, such as region=south, tier=gold. Limits and guardrails can use them"],
  ["X-Tomato-Cache", "“bypass” asks a model even if the cache knows the answer"],
  [
    "X-Tomato-Data-Level",
    "public, internal, confidential or restricted. Only models that are allowed for it are asked",
  ],
] as const;

const REFUSALS = [
  ["401", "The key is missing, wrong or stopped", "keys", "Applications and API keys"],
  ["403", "The key may not use this model or tool", "access", "My access"],
  ["400", "The request is wrong, or a guardrail has refused it. The message says which", "guardrails", "Guardrails"],
  ["429", "A budget or a limit is used up. Retry-After says when to try again", "budgets", "Budgets and rate limits"],
  ["503", "No model could answer. Retry-After says when to try again", "traces", "Request traces"],
] as const;

/** Documentation for whoever connects a program: the way of a request, the code, the addresses, and what can go wrong. */
export default async function StartPage({ params }: TeamPage) {
  const { team: id } = await params;
  const gateway = settings.publicGateway;
  return (
    <>
      <PageHead
        title="Gateway docs"
        about="The hot path of a request, where each step is managed, and how a program uses the gateway."
      />
      <HotPath team={id} />
      <CodeCard
        title="Connect a program"
        about={
          <>
            Any library for OpenAI works: change its address and its key. Put an{" "}
            <Link href={`/teams/${id}/keys`} prefetch={false} className="underline underline-offset-4">
              API key
            </Link>{" "}
            of your team into TOMATO_API_KEY. “auto” is the virtual model that your team has chosen.
          </>
        }
        choiceOf="Language"
        versions={Object.fromEntries(LANGUAGES.map((name) => [name, writeCode(name, gateway, FIRST_QUESTION)]))}
      />
      <CodeCard
        title="Connect tools and knowledge through MCP"
        about={
          <>
            Put the name of one of your{" "}
            <Link href={`/teams/${id}/tools`} prefetch={false} className="underline underline-offset-4">
              MCP servers
            </Link>{" "}
            or{" "}
            <Link href={`/teams/${id}/knowledge`} prefetch={false} className="underline underline-offset-4">
              knowledge bases
            </Link>{" "}
            where it says NAME. Its own page shows the same with the name filled in.
          </>
        }
        choiceOf="Program"
        versions={writeSetup("NAME", `${gateway}/mcp/NAME`)}
      />
      <Card title="Addresses" about="One key for all of them." isFlush>
        <Table label="Addresses" columns={["Address", "What it does"]}>
          {ADDRESSES.map(([address, does]) => (
            <Row key={address}>
              <Cell>
                <code className="text-xs">
                  {gateway}
                  {address}
                </code>{" "}
                <CopyButton text={`${gateway}${address}`} />
              </Cell>
              <Cell isWide>{does}</Cell>
            </Row>
          ))}
        </Table>
      </Card>
      <Card title="Headers that a program can send" about="None of them is needed." isFlush>
        <Table label="Headers" columns={["Header", "What it does"]}>
          {HEADERS.map(([name, does]) => (
            <Row key={name}>
              <Cell>
                <code className="text-xs">{name}</code>
              </Cell>
              <Cell isWide>{does}</Cell>
            </Row>
          ))}
        </Table>
      </Card>
      <Card title="When a request is refused" isFlush>
        <Table label="Refusals" columns={["Status", "What it means", "Where to look"]}>
          {REFUSALS.map(([status, means, page, name]) => (
            <Row key={status}>
              <Cell>{status}</Cell>
              <Cell isWide>{means}</Cell>
              <Cell>
                <Link href={`/teams/${id}/${page}`} prefetch={false} className="underline underline-offset-4">
                  {name}
                </Link>
              </Cell>
            </Row>
          ))}
        </Table>
      </Card>
    </>
  );
}
