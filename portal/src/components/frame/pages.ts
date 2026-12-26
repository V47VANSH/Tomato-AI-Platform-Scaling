import {
  BookOpen,
  Bot,
  Boxes,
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
  Rocket,
  Scale,
  ShieldCheck,
  Split,
  UsersRound,
  Wallet,
  Wrench,
} from "lucide-react";

type Page = { path: string; name: string; Icon: LucideIcon };
type Group = { group: string; pages: Page[]; isOfThePlatform?: boolean }; // only in the menu of the Platform team

/** Every page of a team, in the groups of the menu. The words are those that other gateways for models use too. */
export const PAGES: Group[] = [
  {
    group: "All teams",
    isOfThePlatform: true,
    pages: [
      { path: "teams", name: "Teams and budget caps", Icon: Building2 },
      { path: "health", name: "System health", Icon: HeartPulse },
    ],
  },
  {
    group: "Home",
    pages: [
      { path: "overview", name: "Overview", Icon: ChartLine },
      { path: "start", name: "Gateway docs", Icon: Rocket },
      { path: "change-requests", name: "Change requests", Icon: GitPullRequestArrow },
    ],
  },
  {
    group: "Models",
    pages: [
      { path: "playground", name: "Playground", Icon: MessageSquareText },
      { path: "models", name: "Models", Icon: Cpu },
      { path: "routes", name: "Virtual models", Icon: Split },
      { path: "providers", name: "Provider accounts", Icon: Plug },
    ],
  },
  {
    group: "MCP and tools",
    pages: [
      { path: "tools", name: "MCP servers", Icon: Wrench },
      { path: "virtual-servers", name: "Virtual MCP servers", Icon: Boxes },
      { path: "approvals", name: "Tool approvals", Icon: Hand },
    ],
  },
  {
    group: "Knowledge (RAG)",
    pages: [{ path: "knowledge", name: "Knowledge bases", Icon: BookOpen }],
  },
  {
    group: "Agents and prompts",
    pages: [
      { path: "agents", name: "Agents", Icon: Bot },
      { path: "skills", name: "Skills", Icon: GraduationCap },
      { path: "prompts", name: "Prompts", Icon: NotebookPen },
      { path: "evaluations", name: "Evaluations", Icon: Scale },
    ],
  },
  {
    group: "Controls",
    pages: [
      { path: "guardrails", name: "Guardrails", Icon: ShieldCheck },
      { path: "budgets", name: "Budgets and rate limits", Icon: Wallet },
      { path: "cache", name: "Cache", Icon: DatabaseZap },
    ],
  },
  {
    group: "Observability",
    pages: [
      { path: "numbers", name: "Analytics", Icon: ChartColumn },
      { path: "traces", name: "Request traces", Icon: ListTree },
      { path: "audit-log", name: "Audit log", Icon: FileClock },
    ],
  },
  {
    group: "Access",
    pages: [
      { path: "keys", name: "Applications and API keys", Icon: KeyRound },
      { path: "people", name: "Users and roles", Icon: UsersRound },
      { path: "access", name: "My access", Icon: KeySquare },
      { path: "unused-access", name: "Unused access", Icon: DoorOpen },
    ],
  },
  {
    group: "Settings",
    pages: [
      { path: "kept", name: "Data retention", Icon: Archive },
      { path: "settings-file", name: "Settings as code", Icon: FileCog },
    ],
  },
];

/** "/teams/0199/traces/42"  ->  "traces". Without a page: the first one. */
export function pageOf(address: string): string {
  return address.split("/")[3] || "overview";
}
