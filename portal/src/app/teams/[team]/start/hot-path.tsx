import Link from "next/link";

import { Badge } from "@/components/badge";
import { Card } from "@/components/card";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";

type Stop = { name: string; page: string; does: string; now: string; isMissing?: boolean };

/** The way of a request through the gateway, in its real order (docs/architecture), and how each step is set now. */
export async function HotPath({ team }: { team: string }) {
  const stops = await readStops(team);
  return (
    <Card
      title="The hot path: what the gateway does with every request"
      about="From the key to the last word of the answer. Each step is managed on its own page, and a change counts within about a second."
      isFlush
    >
      <ol className="divide-line divide-y">
        {stops.map(({ name, page, does, now, isMissing }, place) => (
          <li key={page} className="hover:bg-raised/50 flex flex-wrap items-center gap-x-4 gap-y-1 px-5 py-3">
            <span className="bg-accent-soft text-accent grid size-6 shrink-0 place-items-center rounded-full text-xs font-semibold">
              {place + 1}
            </span>
            <div className="min-w-0 flex-1 basis-64">
              <span className="font-medium">{name}</span>
              <span className="text-muted block text-xs">{does}</span>
            </div>
            <Badge tone={isMissing ? "warning" : "neutral"}>{now}</Badge>
            <Link
              href={`/teams/${team}/${page}`}
              prefetch={false}
              aria-label={`Manage: ${name}`}
              className="text-xs underline underline-offset-4"
            >
              Manage
            </Link>
          </li>
        ))}
      </ol>
    </Card>
  );
}

const some = (number: number, one: string, many = `${one}s`) => `${number} ${number === 1 ? one : many}`;

async function readStops(team: string): Promise<Stop[]> {
  const api = await controlPlane();
  const path = { params: { path: { team_id: team } } };
  const [applications, guardrails, policies, routes, budgets, limits, cache, models] = await Promise.all([
    look(api.GET("/api/teams/{team_id}/applications", path)),
    look(api.GET("/api/teams/{team_id}/guardrails", path)),
    look(api.GET("/api/teams/{team_id}/policies", path)),
    look(api.GET("/api/teams/{team_id}/routes", path)),
    look(api.GET("/api/teams/{team_id}/budgets", path)),
    look(api.GET("/api/teams/{team_id}/limits", path)),
    look(api.GET("/api/teams/{team_id}/cache", path)),
    look(api.GET("/api/teams/{team_id}/models", path)),
  ]);
  const checks = policies.companys.length + policies.own.filter((policy) => policy.is_on).length;
  const usable = models.filter((model) => model.is_mine && model.kind !== "service").length;
  const set = budgets.filter((one) => one.limit_micro_inr !== null || one.limit_tokens !== null); // each period has a line
  const rules = set.length + limits.companys.length + limits.own.length;
  const personal = guardrails.pii_mode === "redact" ? "personal data is hidden" : "personal data is refused";
  return [
    {
      name: "API key",
      page: "keys",
      does: "Who is asking, for which team, and may they?",
      now: applications.length ? some(applications.length, "application") : "no application yet",
      isMissing: applications.length === 0,
    },
    {
      name: "Guardrails",
      page: "guardrails",
      does: "Personal data, blocked topics and your policies. They look at the answer too.",
      now: `${personal}, ${some(checks, "policy", "policies")}`,
    },
    {
      name: "Virtual model",
      page: "routes",
      does: "Which models could answer, and in which order?",
      now: `“auto” is ${routes.find((route) => route.is_default)?.name ?? "default"}`,
    },
    {
      name: "Budgets and rate limits",
      page: "budgets",
      does: "Is there enough left? If not, the caller gets a clear refusal, and nothing is spent.",
      now: rules ? some(rules, "limit") : "no limit yet",
      isMissing: rules === 0,
    },
    {
      name: "Cache",
      page: "cache",
      does: "Has somebody asked the same before? Then the answer comes at once and costs nothing.",
      now: cache.policy.enabled ? "on" : "off",
    },
    {
      name: "Model",
      page: "models",
      does: "The first model answers. If it fails, the next one does.",
      now: usable ? some(usable, "model") : "no model yet",
      isMissing: usable === 0,
    },
    {
      name: "Trace and cost",
      page: "traces",
      does: "After the last word, so nobody waits for it: what it cost, and what happened.",
      now: "every request",
    },
  ];
}
