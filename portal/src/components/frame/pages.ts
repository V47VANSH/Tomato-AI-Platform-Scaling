import { ChartLine, ListTree, type LucideIcon } from "lucide-react";

export type Page = { path: string; name: string; Icon: LucideIcon };

/** Every page of a team, in the groups of the menu. */
export const PAGES: { group: string; pages: Page[] }[] = [
  {
    group: "Observe",
    pages: [
      { path: "overview", name: "Overview", Icon: ChartLine },
      { path: "traces", name: "Traces", Icon: ListTree },
    ],
  },
];

/** "/teams/0199/traces/42"  ->  "traces". Without a page: the first one. */
export function pageOf(address: string): string {
  return address.split("/")[3] || "overview";
}
