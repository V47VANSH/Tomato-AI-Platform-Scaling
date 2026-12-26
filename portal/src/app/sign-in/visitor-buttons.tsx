"use client";

import { Building2, SlidersHorizontal, type LucideIcon } from "lucide-react";
import { useActionState } from "react";

import { visitHere } from "@/app/sign-in/actions";
import { doorLook, DoorWords } from "@/app/sign-in/door";
import { Notice } from "@/components/notice";
import type { Visitor } from "@/session/visitors";

const DOORS: { visitor: Visitor; name: string; about: string; Icon: LucideIcon }[] = [
  {
    visitor: "platform",
    name: "Run the whole platform",
    about: "Caps, guardrails, routes and refund limits for all teams.",
    Icon: SlidersHorizontal,
  },
  { visitor: "team", name: "Work in one team", about: "Agents, prompts, keys, budgets and traces.", Icon: Building2 },
];

/** For people who should try the console without an account. The page knows neither the accounts nor their password. */
export function VisitorButtons({ note }: { note: string }) {
  const [refusal, send, isSending] = useActionState(visitHere, null);
  return (
    <form action={send} className="grid gap-2" aria-label="Try it without an account">
      {refusal && <Notice kind="bad">{refusal}</Notice>}
      {DOORS.map(({ visitor, ...words }) => (
        <button key={visitor} name="visitor" value={visitor} disabled={isSending} className={doorLook}>
          <DoorWords {...words} />
        </button>
      ))}
      <p className="text-muted text-xs">
        What you change is real and counts from the next request. All visitors share these two accounts, so write
        nothing private. {note}
      </p>
    </form>
  );
}
