/** Rules about calls of tools, as somebody types and reads them: "amount > 500". */

import type { CompanyToolRule, ToolRuleForm, WaitingCall } from "@/control-plane/schema";
import { partsOf } from "@/words/form-values";
import { EFFECTS } from "@/words/tools";

type Demand = NonNullable<ToolRuleForm["arguments"]>[number];

const SIGNS: Record<Demand["is"], string> = { over: ">", under: "<", equal: "=", other: "!=" };

/** One demand in each line. */
export function readDemands(text: string): Demand[] | null {
  const demands: Demand[] = [];
  for (const line of partsOf(text, "\n")) {
    const parts = /^([\w.-]+)\s*(>|<|!=|=)\s*([^=<>].*)$/.exec(line);
    const is = (Object.keys(SIGNS) as Demand["is"][]).find((one) => SIGNS[one] === parts?.[2]);
    if (!parts || !is) return null;
    demands.push({ name: parts[1]!, is, value: parts[3]!.trim() });
  }
  return demands;
}

export function writeDemands(demands: Demand[]): string {
  return demands.map(({ name, is, value }) => `${name} ${SIGNS[is]} ${value}`).join("\n");
}

/** "shop/refund_order, if it changes, if amount > 500" */
export function describeRule({ tools, effects, arguments: demands }: CompanyToolRule): string {
  const words = [tools.length > 0 ? tools.join(", ") : "all tools"];
  if (effects.length > 0) words.push(`if it ${effects.map((effect) => EFFECTS[effect].name).join(" or ")}`);
  if (demands.length > 0) words.push(`if ${writeDemands(demands).replaceAll("\n", " and ")}`);
  return words.join(", ").replace(/if it unknown|or unknown/, (found) => found.replace("unknown", "is unknown"));
}

/** Every value of a call in a line of its own. */
export function valuesOf(call: Pick<WaitingCall, "arguments">): [string, string][] {
  const values = JSON.parse(call.arguments) as Record<string, unknown>;
  return Object.entries(values).map(([name, value]) => [
    name,
    typeof value === "string" ? value : JSON.stringify(value, null, 2),
  ]);
}
