import { setReleaseRule } from "@/app/teams/[team]/prompts/actions";
import { Card } from "@/components/card";
import { FormDialog } from "@/components/dialog";

type Parts = { team: string; needsApproval: boolean; mayEdit: boolean };

/** The rule is one for all prompts of the team. */
export function ReleaseRule({ team, needsApproval, mayEdit }: Parts) {
  const change = setReleaseRule.bind(null, team, !needsApproval);
  return (
    <Card
      title="Who puts a version into production"
      about="The same for all prompts of this team."
      actions={
        mayEdit &&
        (needsApproval ? (
          <FormDialog
            open="Let one person do it"
            title="Let one person do it alone?"
            about="Then nobody looks at a text before all your programs use it. What already waits still needs its approval."
            change={change}
            submit="Let one person do it"
            isDanger
          />
        ) : (
          <FormDialog
            open="Ask a second person"
            title="Ask a second person?"
            about="Then every version waits until somebody else approves it, also when you go back to an older one."
            change={change}
            submit="Ask a second person"
          />
        ))
      }
    >
      <p>
        {needsApproval
          ? "Two people: one asks, and another one approves it under “Change requests”."
          : "One person who may release does it alone, and it counts at once."}
      </p>
    </Card>
  );
}
