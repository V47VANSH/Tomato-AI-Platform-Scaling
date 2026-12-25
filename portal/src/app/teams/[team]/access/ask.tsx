import { askForAccess } from "@/app/teams/[team]/access/actions";
import { FormDialog } from "@/components/dialog";
import { Choice, TextArea } from "@/components/field";
import type { Application, Thing } from "@/control-plane/schema";
import { THINGS } from "@/words/things";

type Parts = { team: string; thing: Thing; applications: Application[] };

/** A person asks for something that they may not use, or that one of their applications may not use. */
export function Ask({ team, thing, applications }: Parts) {
  return (
    <FormDialog
      open="Ask for access"
      of={thing.name}
      isSmall
      title={`Ask for ${thing.name}`}
      about={`Whoever decides about this ${THINGS[thing.kind].one.toLowerCase()} gets your request. You see the answer under Change requests.`}
      change={askForAccess.bind(null, team, thing.id)}
      submit="Ask"
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <Choice label="For whom" name="application_id">
          {!thing.is_mine && <option value="">For me</option>}
          {applications.map((one) => (
            <option key={one.id} value={one.id}>
              {one.name}
            </option>
          ))}
        </Choice>
        <HowLong />
      </div>
      <TextArea label="What for" name="note" rows={3} maxLength={1000} required />
    </FormDialog>
  );
}

export function HowLong() {
  return (
    <Choice label="For how long" name="days" defaultValue="">
      <option value="">For good</option>
      <option value="1">One day</option>
      <option value="7">7 days</option>
      <option value="30">30 days</option>
      <option value="90">90 days</option>
      <option value="365">One year</option>
    </Choice>
  );
}
