"use client";

import { useState } from "react";

import { CheckBox, Choice } from "@/components/field";
import type { Policy } from "@/control-plane/schema";

type Covers = Policy["covers"];
type Parts = { teams: { id: string; name: string }[]; covers?: Covers; chosen?: string[] };

/** For which teams a policy of the Platform team counts. */
export function CoverFields({ teams, covers: before = "own", chosen = [] }: Parts) {
  const [covers, setCovers] = useState<Covers>(before);
  return (
    <>
      <Choice
        label="For which teams"
        name="covers"
        value={covers}
        onChange={({ target }) => setCovers(target.value as Covers)}
        hint="Other teams see that a rule is there, and cannot change it."
      >
        <option value="own">Only the Platform team itself</option>
        <option value="all">All teams, also new ones</option>
        <option value="chosen">Chosen teams</option>
      </Choice>
      {covers === "chosen" && (
        <fieldset className="grid max-h-48 gap-2 overflow-y-auto">
          <legend className="mb-1.5 font-medium">Teams</legend>
          {teams.map(({ id, name }) => (
            <CheckBox key={id} label={name} name="chosen_team" value={id} defaultChecked={chosen.includes(id)} />
          ))}
        </fieldset>
      )}
    </>
  );
}
