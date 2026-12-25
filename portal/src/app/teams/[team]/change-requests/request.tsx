import { decide, withdraw } from "@/app/teams/[team]/change-requests/actions";
import { Badge, type Tone } from "@/components/badge";
import { FormDialog } from "@/components/dialog";
import { Facts } from "@/components/facts";
import { TextArea } from "@/components/field";
import type { ChangeRequest, NewEndpoint } from "@/control-plane/schema";
import { count, exactRupees, rupees } from "@/words/numbers";
import { wishOf } from "@/words/things";
import { moment } from "@/words/times";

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
      {proposal.kind === "endpoint" && <Model model={proposal} />}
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
  if (proposal.kind === "endpoint") return `The model ${proposal.name} for all teams`;
  if (proposal.kind === "access") return wishOf(proposal);
  const { period, from_micro_inr, to_micro_inr } = proposal;
  return `A cap of ${rupees(to_micro_inr)} ${PERIODS[period]}, instead of ${rupees(from_micro_inr)}`;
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
        change={withdraw.bind(null, proposal.kind, team_id, id)}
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

/** What somebody has to look at before all teams send their messages there. */
function Model({ model }: { model: NewEndpoint }) {
  const can = [model.supports_tools && "tools", model.supports_json_schema && "answers in a given form"];
  return (
    <Facts
      facts={[
        ["Where messages go", <code key="address">{model.base_url}</code>],
        ["Its name there", <code key="name">{model.upstream_name}</code>],
        ["Can do", can.filter(Boolean).join(", ") || "plain answers only"],
        ["Longest conversation", `${count(model.context_window)} tokens`],
        [
          "A million tokens",
          `${exactRupees(model.input_micro_inr_per_mtok)} to read, ${exactRupees(model.output_micro_inr_per_mtok)} to write`,
        ],
        ["Where the price is from", model.price_source],
      ]}
    />
  );
}
