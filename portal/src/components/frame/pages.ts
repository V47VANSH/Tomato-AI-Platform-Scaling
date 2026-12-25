import {
  ChartLine,
  Cpu,
  FileClock,
  GitPullRequestArrow,
  KeyRound,
  ListTree,
  type LucideIcon,
  MessageSquareText,
  ShieldCheck,
  Split,
  UsersRound,
  Wallet,
} from "lucide-react";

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
  {
    group: "Gateway",
    pages: [
      { path: "playground", name: "Playground", Icon: MessageSquareText },
      { path: "models", name: "Models", Icon: Cpu },
      { path: "routes", name: "Routes", Icon: Split },
      { path: "guardrails", name: "Guardrails", Icon: ShieldCheck },
    ],
  },
  {
    group: "Govern",
    pages: [
      { path: "people", name: "People and roles", Icon: UsersRound },
      { path: "change-requests", name: "Change requests", Icon: GitPullRequestArrow },
      { path: "keys", name: "Teams and keys", Icon: KeyRound },
      { path: "budgets", name: "Budgets and limits", Icon: Wallet },
      { path: "audit-log", name: "Audit log", Icon: FileClock },
    ],
  },
];

/** "/teams/0199/traces/42"  ->  "traces". Without a page: the first one. */
export function pageOf(address: string): string {
  return address.split("/")[3] || "overview";
}
