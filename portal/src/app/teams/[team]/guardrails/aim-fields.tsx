import { CoverFields } from "@/app/teams/[team]/guardrails/cover-fields";
import { TextArea } from "@/components/field";
import type { Limit } from "@/control-plane/schema";
import { describeConditions, writeConditions } from "@/words/conditions";

/** For whom a policy or a limit is meant, and for which requests. Both are chosen in the same way, a limit also by provider account. */
export type Aim = Pick<Limit, "covers" | "chosen_teams" | "only_for" | "exceptions">;

const HINT =
  "One in each line. application, environment, person (by email, or by name if you see no emails), model and route (a virtual model) are known. Every other name is a label of the request.";
const HINT_FOR_LIMITS = HINT.replace(
  "model and route (a virtual model)",
  "model, route (a virtual model) and provider (an account)",
);

type Parts = {
  aim?: Aim; // of what there is already
  people: Record<string, string>; // id -> email
  allTeams?: { id: string; name: string }[]; // only for who may make rules for them
  example: string;
  isLimit?: boolean;
};

export function AimFields({ aim, people, allTeams, example, isLimit }: Parts) {
  return (
    <>
      {allTeams && <CoverFields teams={allTeams} covers={aim?.covers} chosen={aim?.chosen_teams} />}
      <TextArea
        label="Only for these requests"
        name="only_for"
        rows={2}
        defaultValue={aim && writeConditions(withEmails(aim.only_for, people))}
        placeholder={"environment = production\nmodel = groq-large, gemini-small"}
        hint={`All must hold. ${isLimit ? HINT_FOR_LIMITS : HINT}`}
      />
      <TextArea
        label="But not for these"
        name="exceptions"
        rows={2}
        defaultValue={aim && writeConditions(withEmails(aim.exceptions, people))}
        placeholder={example}
        hint="One of them is enough."
      />
    </>
  );
}

export function describeAim(
  { covers, chosen_teams, only_for, exceptions }: Aim,
  people: Record<string, string>,
): string {
  const count = chosen_teams.length;
  const chosen = count === 1 ? "one chosen team" : `${count} chosen teams`;
  const words = [covers === "all" ? "all teams" : covers === "chosen" ? chosen : "every request of this team"];
  for (const condition of describeConditions(withEmails(only_for, people))) words.push(`only ${condition}`);
  for (const condition of describeConditions(withEmails(exceptions, people))) words.push(`not ${condition}`);
  return words.join("; ");
}

/** The database knows people by their id. */
function withEmails(conditions: Aim["only_for"], people: Record<string, string>): Aim["only_for"] {
  return conditions.map((condition) =>
    condition.about === "person" ? { ...condition, values: condition.values.map((id) => people[id] ?? id) } : condition,
  );
}
