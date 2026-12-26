"use client";

import { usePathname } from "next/navigation";

import { Notice } from "@/components/notice";
import { FOR_ALL_TEAMS } from "@/words/help";

/** The Platform team has the same pages as every team. Here they say what can be set for all teams. */
export function ForAllTeams() {
  const [, , , page, ...more] = usePathname().split("/"); // "/teams/0199/budgets"
  const text = page && more.length === 0 ? FOR_ALL_TEAMS[page] : undefined;
  if (!text) return null;
  return (
    <Notice>
      <strong>For all teams:</strong> {text}
    </Notice>
  );
}
