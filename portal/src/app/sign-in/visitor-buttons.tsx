"use client";

import { Building2, Eye } from "lucide-react";
import { useActionState } from "react";

import { visitHere } from "@/app/sign-in/actions";
import { Notice } from "@/components/notice";
import type { Visitor } from "@/session/visitors";

const DOORS: { visitor: Visitor; name: string; about: string; Icon: typeof Eye }[] = [
  {
    visitor: "platform",
    name: "See the whole platform",
    about: "All teams, spending and settings. Read only.",
    Icon: Eye,
  },
  { visitor: "team", name: "Work in one team", about: "Make keys, prompts, budgets and guardrails.", Icon: Building2 },
];

/** For people who should look around without an account. The page knows neither the accounts nor their password. */
export function VisitorButtons() {
  const [refusal, send, isSending] = useActionState(visitHere, null);
  return (
    <form action={send} className="grid gap-2" aria-label="Look around without an account">
      {refusal && <Notice kind="bad">{refusal}</Notice>}
      {DOORS.map(({ visitor, name, about, Icon }) => (
        <button
          key={visitor}
          name="visitor"
          value={visitor}
          disabled={isSending}
          className="border-line hover:bg-raised flex items-center gap-3 rounded-xl border p-3 text-left transition disabled:cursor-not-allowed disabled:opacity-50"
        >
          <Icon className="text-accent size-5 shrink-0" aria-hidden="true" />
          <span>
            <span className="block font-medium">{name}</span>
            <span className="text-muted block text-xs">{about}</span>
          </span>
        </button>
      ))}
      <p className="text-muted text-xs">
        Teams marked “example” have invented data. All visitors share these two accounts, so write nothing private.
      </p>
    </form>
  );
}
