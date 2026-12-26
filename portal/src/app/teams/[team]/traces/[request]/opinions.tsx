import { judge, takeOpinionBack } from "@/app/teams/[team]/traces/[request]/actions";
import { Card } from "@/components/card";
import { FormDialog } from "@/components/dialog";
import { Choice } from "@/components/field";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";
import { REASONS } from "@/words/opinions";

type Parts = { path: { team_id: string; request_id: string }; mayJudge: boolean };

/** Was the answer good? The page "Numbers" compares the models by it. */
export async function Opinions({ path, mayJudge }: Parts) {
  const { mine, good, bad } = await look(
    (await controlPlane()).GET("/api/teams/{team_id}/requests/{request_id}/opinions", { params: { path } }),
  );
  const said = mine && (mine.is_good ? "You said that it was good." : `You said: ${REASONS[mine.reason ?? "other"]}.`);
  return (
    <Card title="Was the answer good?" about="It is counted for the model on the page “Analytics”.">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p>
          {good} good, {bad} not good. {said}
        </p>
        {mayJudge && (
          <div className="flex flex-wrap gap-2">
            {!mine?.is_good && (
              <FormDialog
                open="It was good"
                isSmall
                title="Was this answer good?"
                change={judge.bind(null, path, true)}
                submit="Yes, it was"
              />
            )}
            <FormDialog
              open="It was not good"
              isSmall
              title="What was wrong with it?"
              change={judge.bind(null, path, false)}
              submit="Save"
            >
              <Choice label="Reason" name="reason" defaultValue={mine?.reason ?? "wrong"}>
                {Object.entries(REASONS).map(([value, name]) => (
                  <option key={value} value={value}>
                    {name}
                  </option>
                ))}
              </Choice>
            </FormDialog>
            {mine && (
              <FormDialog
                open="Take back"
                of="what you said"
                isSmall
                title="Take back what you said?"
                change={takeOpinionBack.bind(null, path)}
                submit="Take back"
              />
            )}
          </div>
        )}
      </div>
    </Card>
  );
}
