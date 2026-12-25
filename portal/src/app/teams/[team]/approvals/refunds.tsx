import Link from "next/link";

import { decideAboutRefund } from "@/app/teams/[team]/approvals/actions";
import { Badge } from "@/components/badge";
import { Card } from "@/components/card";
import { FormDialog } from "@/components/dialog";
import { TextArea } from "@/components/field";
import { NothingHere } from "@/components/nothing-here";
import type { Refund, RefundRules } from "@/control-plane/schema";
import { exactRupees } from "@/words/numbers";
import { describeRules, PROBLEMS, REFUND_STATES } from "@/words/refunds";
import { moment } from "@/words/times";

type Parts = { team: string; rules: RefundRules | null; refunds: Refund[] };

/** Refunds that customers have asked for in the support chat. */
export function Refunds({ team, rules, refunds }: Parts) {
  const waiting = refunds.filter((refund) => refund.status === "waiting");
  const decided = refunds.filter((refund) => refund.status !== "waiting");
  return (
    <>
      <Card
        title="Refunds that wait"
        about={rules ? describeRules(rules) : "The Platform team has ended refunds by agents of this team."}
        isFlush
      >
        {waiting.length > 0 ? (
          <List team={team} refunds={waiting} />
        ) : (
          <NothingHere title="No refund waits">Small ones are made at once, and stand below.</NothingHere>
        )}
      </Card>
      {decided.length > 0 && (
        <Card title="Decided refunds" isFlush>
          <List team={team} refunds={decided} />
        </Card>
      )}
    </>
  );
}

function List({ team, refunds }: { team: string; refunds: Refund[] }) {
  return (
    <ul className="divide-line divide-y">
      {refunds.map((refund) => (
        <OneRefund key={refund.id} team={team} refund={refund} />
      ))}
    </ul>
  );
}

function OneRefund({ team, refund }: { team: string; refund: Refund }) {
  const { word, tone } = REFUND_STATES[refund.status];
  const amount = exactRupees(refund.amount_micro_inr);
  return (
    <li className="grid gap-2 px-5 py-4" aria-label={refund.order_number}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="flex flex-wrap items-center gap-2 font-medium">
            {amount} for {refund.customer}
            <Badge tone={tone}>{word}</Badge>
          </h3>
          <p className="mt-0.5">
            {refund.items.join(", ")} {PROBLEMS[refund.problem]}, of an order for {exactRupees(refund.order_micro_inr)}{" "}
            from {refund.restaurant}
          </p>
        </div>
        {refund.status === "waiting" && <Decision team={team} refund={refund} amount={amount} />}
      </div>
      {refund.words && <blockquote className="border-line border-l-2 pl-3 break-words">{refund.words}</blockquote>}
      <p className="text-muted text-xs">
        {refund.why} {refund.order_number}, {moment(refund.created_at)}, asked for by {refund.agent}.{" "}
        {refund.session_id && (
          <Link
            href={`/teams/${team}/agents/${refund.agent_id}/talk/${refund.session_id}`}
            prefetch={false}
            className="underline"
          >
            The conversation
          </Link>
        )}
      </p>
      {refund.decided_by && refund.decided_at && (
        <p className="text-muted break-words">
          Decided by {refund.decided_by}, {moment(refund.decided_at)}
          {refund.note && `: ${refund.note}`}
        </p>
      )}
    </li>
  );
}

function Decision({ team, refund, amount }: { team: string; refund: Refund; amount: string }) {
  return (
    <div className="flex gap-1">
      <FormDialog
        open="Approve"
        of={refund.order_number}
        look="main"
        isSmall
        title={`Refund ${amount} to ${refund.customer}?`}
        about="The money is paid at once, and the customer sees it in the chat."
        change={decideAboutRefund.bind(null, team, refund.id, true)}
        submit="Refund"
      >
        <TextArea
          label="A word to the customer"
          name="note"
          rows={2}
          maxLength={500}
          hint="It can stay empty. The customer reads it."
        />
      </FormDialog>
      <FormDialog
        open="Refuse"
        of={refund.order_number}
        look="danger"
        isSmall
        title={`Refuse ${amount} to ${refund.customer}?`}
        about="These items cannot be asked for again in the chat."
        change={decideAboutRefund.bind(null, team, refund.id, false)}
        submit="Refuse"
        isDanger
      >
        <TextArea label="Why" name="note" rows={3} maxLength={500} hint="The customer reads it." required />
      </FormDialog>
    </div>
  );
}
