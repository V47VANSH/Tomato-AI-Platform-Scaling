import Link from "next/link";

import { decide, withdraw } from "@/app/teams/[team]/change-requests/actions";
import { Badge, type Tone } from "@/components/badge";
import { FormDialog } from "@/components/dialog";
import { Facts } from "@/components/facts";
import { TextArea } from "@/components/field";
import { CachePrice } from "@/components/cache-price";
import { PriceSource } from "@/components/price-source";
import { Cell, Row, Table } from "@/components/table";
import type { ChangeRequest, NewEndpoint, NewModel, NewTools } from "@/control-plane/schema";
import { count, rupees } from "@/words/numbers";
import { DATA_LEVELS, FORMATS, MODEL_KINDS, writePrice } from "@/words/providers";
import { wishOf } from "@/words/things";
import { moment } from "@/words/times";
import { EFFECTS, writeCall } from "@/words/tools";

type NewRelease = Extract<ChangeRequest["proposal"], { kind: "release" }>;

const TONES: Record<ChangeRequest["status"], Tone> = {
  waiting: "info",
  approved: "good",
  refused: "bad",
  withdrawn: "neutral",
};
const PERIODS = { day: "each day", month: "each month", total: "in total" };

type Parts = {
  request: ChangeRequest;
  me: string;
  mayDecide: boolean;
  team: string; // whose page this is
};

export function Request({ request, me, mayDecide, team: here }: Parts) {
  const { proposal, team, team_id, note, requester, requested_at, status, decider, decided_at, reason } = request;
  const title = nameOf(request);
  return (
    <li className="grid gap-3 px-5 py-4" aria-label={title}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="font-medium">
            {title} <Badge tone={TONES[status]}>{status}</Badge>
          </h3>
          <p className="text-muted mt-0.5 text-xs">
            {team_id !== here && `${team}: `}
            {requester ?? "somebody who left"}, {moment(requested_at)}
          </p>
        </div>
        {status === "waiting" && <Decision request={request} title={title} me={me} mayDecide={mayDecide} />}
      </div>
      <blockquote className="border-line border-l-2 pl-3 break-words whitespace-pre-line">{note}</blockquote>
      {proposal.kind === "endpoint" && <Account account={proposal} />}
      {proposal.kind === "release" && team_id === here && (
        <p>
          <Link
            href={`/teams/${here}/prompts/${proposal.prompt_id}?version=${proposal.version_id}`}
            prefetch={false}
            className="underline underline-offset-4"
          >
            Read the text, and what is different
          </Link>
        </p>
      )}
      {proposal.kind === "tool" && <Tools wish={proposal} />}
      {decided_at && status !== "withdrawn" && (
        <p className="text-muted break-words">
          {status === "approved" ? "Approved" : "Refused"} by {decider ?? `the team ${request.decided_in}`},{" "}
          {moment(decided_at)}
          {reason && `: ${reason}`}
        </p>
      )}
    </li>
  );
}

function nameOf({ proposal }: ChangeRequest): string {
  if (proposal.kind === "endpoint") return `The provider account ${proposal.name}`;
  if (proposal.kind === "access") return wishOf(proposal);
  if (proposal.kind === "tool") return `${proposal.is_new ? "The tool server" : "More tools of"} ${proposal.name}`;
  if (proposal.kind === "release") return releaseOf(proposal);
  const { period, from_micro_inr, to_micro_inr } = proposal;
  return `A cap of ${rupees(to_micro_inr)} ${PERIODS[period]}, instead of ${rupees(from_micro_inr)}`;
}

function releaseOf({ name, number, from_number }: NewRelease): string {
  const before = from_number === null ? "" : `, instead of version ${from_number}`;
  return `Version ${number} of the prompt ${name} in production${before}`;
}

/** The control plane refuses it too if somebody decides about their own wish. */
function Decision({
  request,
  title,
  me,
  mayDecide,
}: {
  request: ChangeRequest;
  title: string;
  me: string;
  mayDecide: boolean;
}) {
  const { id, team_id, decided_in_team_id, decided_in, proposal, requested_by } = request;
  if (requested_by === me) {
    return (
      <FormDialog
        open="Withdraw"
        of={title}
        isSmall
        title="Withdraw this request?"
        about="Nobody decides about it any more. You can ask again."
        change={withdraw.bind(null, team_id, id)}
        submit="Withdraw"
      />
    );
  }
  if (!mayDecide) return <span className="text-muted text-xs">{decided_in} decides</span>;
  return (
    <div className="flex gap-1">
      <FormDialog
        open="Approve"
        of={title}
        look="main"
        isSmall
        title="Approve this?"
        about={`${title}. It counts at once.`}
        change={decide.bind(null, proposal.kind, decided_in_team_id, id, true)}
        submit="Approve"
      >
        <TextArea label="A word to them" name="reason" rows={2} maxLength={1000} hint="Can stay empty." />
      </FormDialog>
      <FormDialog
        open="Refuse"
        of={title}
        look="danger"
        isSmall
        title="Refuse this?"
        about={`${title}.`}
        change={decide.bind(null, proposal.kind, decided_in_team_id, id, false)}
        submit="Refuse"
        isDanger
      >
        <TextArea label="Why" name="reason" rows={3} maxLength={1000} hint="So that they know what to do." required />
      </FormDialog>
    </div>
  );
}

/** What somebody has to look at before anybody's messages go there. */
function Account({ account }: { account: NewEndpoint }) {
  return (
    <>
      <Facts
        facts={[
          ["Where messages go", <code key="address">{account.base_url}</code>],
          ["Asked in", FORMATS[account.format]],
          ["Data up to", DATA_LEVELS[account.data_level].about],
          ["More headers", account.header_names.join(", ") || "none"],
        ]}
      />
      <Table
        label={`Models of ${account.name}`}
        columns={[
          "Model",
          "Kind",
          "Can do",
          { name: "Longest input", isNumber: true },
          "Price, for a million tokens read and written or for a call",
        ]}
      >
        {account.models.map((model) => (
          <Row key={model.name}>
            <Cell>
              <code className="font-medium">{model.name}</code>
              <span className="text-muted block text-xs">{model.upstream_name}</span>
            </Cell>
            <Cell>{MODEL_KINDS[model.kind].name}</Cell>
            <Cell>{abilitiesOf(model)}</Cell>
            <Cell isNumber>{model.kind === "service" ? "–" : count(model.context_window)}</Cell>
            <Cell>
              {writePrice(model.kind, model)}
              <CachePrice price={model} />
              <span className="text-muted block text-xs">
                <PriceSource source={model.price_source}>{sourceOf(model)}</PriceSource>
              </span>
            </Cell>
          </Row>
        ))}
      </Table>
    </>
  );
}

/** What models will be able to do, and with whose words. A server can write things there that only a model takes seriously. */
function Tools({ wish }: { wish: NewTools }) {
  return (
    <>
      <Facts
        facts={[
          ["Where calls go", <code key="address">{wish.url}</code>],
          ["Under whose name", wish.sign_in === "person" ? "everybody signs in there themselves" : "all together"],
          ["Data up to", DATA_LEVELS[wish.data_level].about],
          ["More headers", wish.header_names.join(", ") || "none"],
        ]}
      />
      <Table
        label={`Tools of ${wish.name}`}
        columns={["Tool", "What the model reads", "In the world", "The server says", "Each call"]}
      >
        {wish.tools.map((tool) => (
          <Row key={tool.name}>
            <Cell>
              <code className="font-medium">{tool.name}</code>
              {tool.call && <code className="text-muted block text-xs">{writeCall(tool.call)}</code>}
            </Cell>
            <Cell isWide>
              <span className="whitespace-pre-line">{tool.description}</span>
              <details className="text-muted text-xs">
                <summary>Its values</summary>
                <pre className="whitespace-pre-wrap">{JSON.stringify(tool.input_schema, null, 2)}</pre>
              </details>
            </Cell>
            <Cell>
              <Badge tone={EFFECTS[tool.effect].tone}>{EFFECTS[tool.effect].name}</Badge>
            </Cell>
            <Cell>{EFFECTS[tool.says_effect].name}</Cell>
            <Cell>{tool.needs_approval ? "a person is asked" : "at once"}</Cell>
          </Row>
        ))}
      </Table>
    </>
  );
}

function abilitiesOf({ supports_tools, supports_json_schema }: NewModel): string {
  const abilities = [supports_tools && "tools", supports_json_schema && "answers in a given form"];
  return abilities.filter(Boolean).join(", ") || "–";
}

function sourceOf({ price_source }: NewModel): string {
  return price_source.startsWith("https://") ? new URL(price_source).host : price_source;
}
