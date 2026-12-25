import {
  BookOpen,
  Bot,
  Building2,
  ChartColumn,
  ChartLine,
  Cpu,
  DoorOpen,
  Archive,
  DatabaseZap,
  FileClock,
  FileCog,
  GitPullRequestArrow,
  GraduationCap,
  Hand,
  HeartPulse,
  KeyRound,
  KeySquare,
  ListTree,
  type LucideIcon,
  MessageSquareText,
  NotebookPen,
  Plug,
  Scale,
  ShieldCheck,
  Split,
  UsersRound,
  Wallet,
  Wrench,
} from "lucide-react";

type Page = { path: string; name: string; Icon: LucideIcon };
type Group = { group: string; pages: Page[]; isOfThePlatform?: boolean }; // only in the menu of the Platform team

/** Every page of a team, in the groups of the menu: what one sees, uses, builds, rules, watches, and who may do it. */
export const PAGES: Group[] = [
  {
    group: "Home",
    pages: [
      { path: "overview", name: "Overview", Icon: ChartLine },
      { path: "access", name: "My access", Icon: KeySquare },
      { path: "change-requests", name: "Change requests", Icon: GitPullRequestArrow },
    ],
  },
  {
    group: "Use",
    pages: [
      { path: "playground", name: "Playground", Icon: MessageSquareText },
      { path: "models", name: "Models", Icon: Cpu },
      { path: "routes", name: "Routes", Icon: Split },
    ],
  },
  {
    group: "Build",
    pages: [
      { path: "providers", name: "Provider accounts", Icon: Plug },
      { path: "tools", name: "Tools", Icon: Wrench },
      { path: "knowledge", name: "Knowledge", Icon: BookOpen },
      { path: "prompts", name: "Prompts", Icon: NotebookPen },
      { path: "evaluations", name: "Evaluations", Icon: Scale },
      { path: "agents", name: "Agents", Icon: Bot },
      { path: "skills", name: "Skills", Icon: GraduationCap },
    ],
  },
  {
    group: "Rules",
    pages: [
      { path: "guardrails", name: "Guardrails", Icon: ShieldCheck },
      { path: "approvals", name: "Tool approvals", Icon: Hand },
      { path: "budgets", name: "Budgets and limits", Icon: Wallet },
      { path: "cache", name: "Cache", Icon: DatabaseZap },
      { path: "kept", name: "What is kept", Icon: Archive },
      { path: "settings-file", name: "Settings as a file", Icon: FileCog },
    ],
  },
  {
    group: "Watch",
    pages: [
      { path: "numbers", name: "Numbers", Icon: ChartColumn },
      { path: "traces", name: "Traces", Icon: ListTree },
      { path: "audit-log", name: "Audit log", Icon: FileClock },
    ],
  },
  {
    group: "People",
    pages: [
      { path: "people", name: "People and roles", Icon: UsersRound },
      { path: "keys", name: "Applications and keys", Icon: KeyRound },
      { path: "unused-access", name: "Unused access", Icon: DoorOpen },
    ],
  },
  {
    group: "Platform",
    isOfThePlatform: true,
    pages: [
      { path: "teams", name: "Teams", Icon: Building2 },
      { path: "health", name: "Health", Icon: HeartPulse },
    ],
  },
];

/** "/teams/0199/traces/42"  ->  "traces". Without a page: the first one. */
export function pageOf(address: string): string {
  return address.split("/")[3] || "overview";
}
