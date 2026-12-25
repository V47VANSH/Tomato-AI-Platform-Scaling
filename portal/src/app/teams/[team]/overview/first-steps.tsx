import { Check } from "lucide-react";
import Link from "next/link";

import { Card } from "@/components/card";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";

/** For a team that has not asked anything yet: what is still to do, and where. */
export async function FirstSteps({ team }: { team: string }) {
  const api = await controlPlane();
  const path = { params: { path: { team_id: team } } };
  const [models, applications, limits] = await Promise.all([
    look(api.GET("/api/teams/{team_id}/models", path)),
    look(api.GET("/api/teams/{team_id}/applications", path)),
    look(api.GET("/api/teams/{team_id}/budgets", path)),
  ]);
  const steps = [
    { what: "Have a model that the team may use", page: "models", isDone: models.some((model) => model.is_mine) },
    { what: "Set a budget", page: "budgets", isDone: limits.length > 0 },
    { what: "Ask the first question in the playground", page: "playground", isDone: false },
    {
      what: "Make an application and its key, for your program",
      page: "keys",
      isDone: applications.some(({ keys }) => keys > 0),
    },
  ];
  return (
    <Card title="First steps" about="Nobody in this team has asked anything in this time.">
      <ol className="grid gap-2">
        {steps.map(({ what, page, isDone }) => (
          <li key={page} className="flex items-center gap-2.5">
            <span className="border-line grid size-5 shrink-0 place-items-center rounded-full border">
              {isDone && <Check className="text-good size-3.5" aria-label="done" />}
            </span>
            <Link href={`/teams/${team}/${page}`} prefetch={false} className={isDone ? "text-muted" : "underline"}>
              {what}
            </Link>
          </li>
        ))}
      </ol>
    </Card>
  );
}
