import Link from "next/link";

import { decideAboutCall } from "@/app/teams/[team]/approvals/actions";
import { Badge, type Tone } from "@/components/badge";
import { FormDialog } from "@/components/dialog";
import { Facts } from "@/components/facts";
import { TextArea } from "@/components/field";
import type { WaitingCall } from "@/control-plane/schema";
import { moment } from "@/words/times";
import { valuesOf } from "@/words/tool-rules";
import { EFFECTS } from "@/words/tools";

const STATES: Record<WaitingCall["status"], { word: string; tone: Tone }> = {
  waiting: { word: "waiting", tone: "info" },
  approved: { word: "approved, not used yet", tone: "good" },
  used: { word: "approved and done", tone: "good" },
  refused: { word: "refused", tone: "bad" },
};

type Parts = { team: string; call: WaitingCall; mayDecide: boolean };

/** One call of a tool, with everything that somebody has to know to decide about it. */
export function Call({ team, call, mayDecide }: Parts) {
  const values = valuesOf(call);
  return (
    <li className="grid gap-3 px-5 py-4" aria-label={call.tool}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="flex flex-wrap items-center gap-2 font-medium">
            <code>{call.tool}</code>
            <Badge tone={EFFECTS[call.effect].tone}>{EFFECTS[call.effect].name}</Badge>
            <Badge tone={STATES[call.status].tone}>{STATES[call.status].word}</Badge>
          </h3>
          <p className="text-muted mt-0.5 text-xs">
            {call.asked_by ? `${call.asked_by}, with ${call.application}` : `The application ${call.application}`},{" "}
            {moment(call.created_at)}.{" "}
            {call.why ? `It waits because of the rule ${call.why}.` : "Each call of this tool waits."}{" "}
            <Link href={`/teams/${team}/traces/${call.request_id}`} prefetch={false} className="underline">
              Its trace
            </Link>
          </p>
        </div>
        {call.status === "waiting" && <Decision team={team} call={call} mayDecide={mayDecide} />}
      </div>
      {values.length > 0 ? (
        <Facts
          facts={values.map(([name, value]) => [
            name,
            <span key={name} className="break-words whitespace-pre-wrap">
              {value}
            </span>,
          ])}
        />
      ) : (
        <p className="text-muted">It has no values.</p>
      )}
      {call.decided_at && (
        <p className="text-muted break-words">
          {call.status === "refused" ? "Refused" : "Approved"} by {call.decided_by}, {moment(call.decided_at)}
          {call.reason && `: ${call.reason}`}
        </p>
      )}
    </li>
  );
}

/** The control plane refuses it too if somebody decides about their own call. */
function Decision({ team, call, mayDecide }: Parts) {
  if (call.is_mine) return <span className="text-muted text-xs">Somebody else decides, because you want it</span>;
  if (!mayDecide) return null;
  return (
    <div className="flex gap-1">
      <FormDialog
        open="Approve"
        of={call.tool}
        look="main"
        isSmall
        title={`Allow this call of ${call.tool}?`}
        about="It can happen once, with exactly these values, within a day."
        change={decideAboutCall.bind(null, team, call.id, true)}
        submit="Approve"
      />
      <FormDialog
        open="Refuse"
        of={call.tool}
        look="danger"
        isSmall
        title={`Refuse this call of ${call.tool}?`}
        about="For the next hour the same call gets this answer."
        change={decideAboutCall.bind(null, team, call.id, false)}
        submit="Refuse"
        isDanger
      >
        <TextArea
          label="Why"
          name="reason"
          rows={3}
          maxLength={1000}
          hint="The model reads it and can do something else."
          required
        />
      </FormDialog>
    </div>
  );
}
