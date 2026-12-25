import { CheckBox, Choice, Field, TextArea } from "@/components/field";
import type { AgentSchedule, Member, RoleInUse } from "@/control-plane/schema";
import { DAYS } from "@/words/agents";

export type AboutAgent = { title: string; description: string; owner_id: string | null; role_id: string };
type Parts = { agent?: AboutAgent; maker?: string; people: Member[]; roles: RoleInUse[] };

/** "maker": whoever makes a new one answers for it, until somebody else is chosen. */
export function AboutFields({ agent, maker, people, roles }: Parts) {
  return (
    <>
      <Field
        label="What people call it"
        name="title"
        defaultValue={agent?.title}
        placeholder="Morning news"
        maxLength={100}
        required
      />
      <TextArea
        label="What it does"
        name="description"
        rows={2}
        maxLength={500}
        defaultValue={agent?.description}
        placeholder="Tells the team every morning what has changed"
        hint="People read it, and other agents that may ask it."
      />
      <Choice
        label="Who answers for it"
        name="owner_id"
        defaultValue={(agent ? agent.owner_id : maker) ?? ""}
        hint="Whom to ask when it costs too much or does something wrong."
      >
        <option value="">Nobody yet</option>
        {people.map((person) => (
          <option key={person.id} value={person.id}>
            {person.name}
          </option>
        ))}
      </Choice>
      <Choice
        label="Its role"
        name="role_id"
        defaultValue={agent?.role_id ?? roles.find((role) => role.name === "Viewer")?.id}
        hint="What it may do at most. If it works for a person, it may only do what both of them may do."
      >
        {roles.map((role) => (
          <option key={role.id} value={role.id}>
            {role.name}
          </option>
        ))}
      </Choice>
    </>
  );
}

export function ScheduleFields({ schedule }: { schedule?: AgentSchedule }) {
  return (
    <>
      <Field
        label="Name"
        name="name"
        maxLength={100}
        defaultValue={schedule?.name}
        placeholder="Every morning"
        required
      />
      <TextArea
        label="What it is asked"
        name="question"
        rows={3}
        maxLength={20_000}
        defaultValue={schedule?.question}
        required
      />
      <fieldset className="grid gap-2">
        <legend className="mb-1.5 font-medium">Days</legend>
        <div className="grid grid-cols-2 gap-2">
          {DAYS.map((day, place) => (
            <CheckBox
              key={day}
              label={day}
              name="days"
              value={place + 1}
              defaultChecked={schedule ? schedule.days.includes(place + 1) : place < 5}
            />
          ))}
        </div>
      </fieldset>
      <Field
        label="At"
        name="at_time"
        type="time"
        defaultValue={schedule?.at_time.slice(0, 5) ?? "08:00"}
        hint="By India's clock."
        required
      />
      <CheckBox label="Switched on" name="enabled" defaultChecked={schedule?.enabled ?? true} />
    </>
  );
}
