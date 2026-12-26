import Link from "next/link";

import { STRATEGIES } from "@/app/teams/[team]/routes/strategies";
import { TargetFields } from "@/app/teams/[team]/routes/target-fields";
import { Badge } from "@/components/badge";
import { Card } from "@/components/card";
import { FormDialog } from "@/components/dialog";
import { Field } from "@/components/field";
import type { Change } from "@/components/form";
import { NothingHere } from "@/components/nothing-here";
import { Cell, Row, Table } from "@/components/table";
import type { Outcome } from "@/control-plane/answers";
import type { Model, Route } from "@/control-plane/schema";
import { MODEL_KINDS } from "@/words/providers";
import { describeRules } from "@/words/route-rules";

type Actions = {
  save: (route: string | null, before: Outcome, form: FormData) => Promise<Outcome>;
  remove: (route: string) => Promise<Outcome>;
  choose?: (route: string) => Promise<Outcome>; // as the default route. Only a team has one
};

type Parts = Actions & {
  team: string;
  title: string;
  about: string;
  routes: Route[];
  models: Model[]; // that these routes can use
  mayEdit: boolean;
  hasReports?: boolean; // for people who may see the use of this team
  isOfThePlatform?: boolean; // these routes belong to all teams, and are changed here
};

export function Routes({
  team,
  title,
  about,
  routes,
  models,
  mayEdit,
  isOfThePlatform = false,
  hasReports = false,
  ...actions
}: Parts) {
  // The models of the pretend provider are not in the list, so such a route could not be saved again.
  const isForTests = ({ targets }: Route) =>
    targets.some((target) => target.is_usable && !models.some((model) => model.id === target.model_id));
  return (
    <Card
      title={title}
      about={about}
      isFlush
      actions={
        mayEdit && (
          <RouteDialog
            open="New virtual model"
            title="New virtual model"
            change={actions.save.bind(null, null)}
            models={models}
            mayCopy={!isOfThePlatform}
          />
        )
      }
    >
      {routes.length === 0 ? (
        <NothingHere title="No virtual model yet" />
      ) : (
        <Table label={title} columns={["Name", "Models", ...(mayEdit ? [{ name: "Actions", isHidden: true }] : [])]}>
          {routes.map((route) => (
            <Row key={route.id}>
              <Cell>
                <Link
                  href={`/teams/${team}/things/${route.id}`}
                  prefetch={false}
                  className="font-mono font-medium underline-offset-4 hover:underline"
                >
                  {route.name}
                </Link>{" "}
                {actions.choose && route.is_default && <Badge tone="accent">used for “auto”</Badge>}{" "}
                {route.kind !== "chat" && <Badge>{MODEL_KINDS[route.kind].name}</Badge>}{" "}
                {route.is_shared && !isOfThePlatform && <Badge>for all teams</Badge>}{" "}
                {route.owner && <Badge>from {route.owner}</Badge>}{" "}
                {!route.is_mine && <Badge tone="warning">not for you yet</Badge>}{" "}
                {isForTests(route) && <Badge>only for teams of tests</Badge>}
                <span className="text-muted block text-xs">{describeRoute(route)}</span>
                {hasReports && !route.owner && (
                  <Link
                    href={`/teams/${team}/routes/${route.id}`}
                    prefetch={false}
                    className="text-xs underline underline-offset-4"
                    aria-label={`How its models do: ${route.name}`}
                  >
                    How its models do
                  </Link>
                )}
              </Cell>
              <Cell isWide>
                {route.owner ? <span className="text-muted">chosen by {route.owner}</span> : <Targets route={route} />}
              </Cell>
              {mayEdit && (
                <Cell>
                  <Changes
                    route={route}
                    models={models}
                    isOurs={route.is_shared === isOfThePlatform && !route.owner && !isForTests(route)}
                    {...actions}
                  />
                </Cell>
              )}
            </Row>
          ))}
        </Table>
      )}
    </Card>
  );
}

function describeRoute({ strategy, keeps_model_s, slow_after_ms, is_personal, shadow }: Route): string {
  const words = [STRATEGIES[strategy].name];
  if (keeps_model_s) words.push(`a conversation stays ${Math.ceil(keeps_model_s / 60)} minutes with its model`);
  if (slow_after_ms) words.push(`slower than ${slow_after_ms} ms goes to the end`);
  if (is_personal) words.push("answers are personal, and never from the cache");
  if (shadow) words.push(`${shadow.percent}% are copied to ${shadow.model}${shadow.is_usable ? "" : ", which is off"}`);
  return words.join("; ");
}

function Targets({ route }: { route: Route }) {
  const all = route.targets.reduce((sum, { weight }) => sum + weight, 0);
  return (
    <ol className="flex flex-wrap gap-x-4 gap-y-1">
      {route.targets.map(({ model_id, model, weight, is_usable, rules }) => (
        <li key={model_id} className={is_usable ? "" : "text-muted line-through"}>
          <code>{model}</code>
          {route.strategy === "weighted" && <span className="text-muted"> {Math.round((100 * weight) / all)}%</span>}
          {!is_usable && <span className="sr-only"> (switched off)</span>}
          {describeRules(rules).length > 0 && (
            <span className="text-muted block text-xs">{describeRules(rules).join("; ")}</span>
          )}
        </li>
      ))}
    </ol>
  );
}

function Changes({
  route,
  models,
  isOurs,
  save,
  remove,
  choose,
}: Actions & { route: Route; models: Model[]; isOurs: boolean }) {
  return (
    <div className="flex justify-end gap-1">
      {choose && route.has_team && !route.is_default && route.kind === "chat" && (
        <FormDialog
          open="Use for auto"
          of={route.name}
          isSmall
          title={`Use ${route.name} for “auto”?`}
          about="From the next second on, requests for “auto” go there. So does the fallback of a model that was asked by its name."
          change={choose.bind(null, route.id)}
          submit="Use it"
        />
      )}
      {isOurs && (
        <>
          <RouteDialog
            open="Change"
            title={`Change ${route.name}`}
            change={save.bind(null, route.id)}
            models={models}
            route={route}
            mayCopy={!route.is_shared}
          />
          <FormDialog
            open="Remove"
            of={route.name}
            isSmall
            look="danger"
            title={`Remove the virtual model ${route.name}?`}
            about="Requests that ask for it are refused from then on."
            change={remove.bind(null, route.id)}
            submit="Remove"
            isDanger
          />
        </>
      )}
    </div>
  );
}

type DialogParts = { open: string; title: string; change: Change; models: Model[]; route?: Route; mayCopy: boolean };

function RouteDialog({ open, title, change, models, route, mayCopy }: DialogParts) {
  return (
    <FormDialog
      open={open}
      of={route?.name}
      look={route ? "plain" : "main"}
      isSmall={!!route}
      title={title}
      change={change}
      submit="Save"
    >
      <Field
        label="Name"
        name="name"
        defaultValue={route?.name}
        maxLength={60}
        pattern="[a-z0-9]+([.\-][a-z0-9]+)*"
        title="Small letters and numbers, with - or . between them, like support-chat"
        placeholder="support-chat"
        hint="What a caller writes as the model."
        required
      />
      <TargetFields models={models} route={route} mayCopy={mayCopy} />
    </FormDialog>
  );
}
