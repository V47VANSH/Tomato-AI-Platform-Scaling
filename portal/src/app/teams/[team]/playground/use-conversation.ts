import { useRef, useState } from "react";

import type { Wish } from "@/app/api/playground/route";
import type { Turn } from "@/app/teams/[team]/playground/messages";
import type { Question } from "@/gateway/ask";
import { readWords } from "@/gateway/events";

/** A conversation with a model. The words appear as they are written. */
export function useConversation(team: string, name: string) {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [isAsking, setAsking] = useState(false);
  const stopper = useRef<AbortController>(null);
  const nextKey = useRef(0);

  const change = (key: number, values: Partial<Turn>) =>
    setTurns((all) => all.map((turn) => (turn.key === key ? { ...turn, ...values } : turn)));

  async function ask(text: string, question: Question) {
    const key = nextKey.current++;
    const { signal } = (stopper.current = new AbortController());
    setTurns((all) => [...all, { key, question: text, words: "", state: "asked" }]);
    setAsking(true);
    try {
      const wish: Wish = { team, conversation: name, question };
      const answer = await fetch("/api/playground", { method: "POST", body: JSON.stringify(wish), signal });
      const { headers } = answer;
      change(key, {
        requestId: headers.get("x-request-id") ?? undefined,
        servedBy: headers.get("x-tomato-model") ?? undefined,
      });
      if (!answer.ok) throw new Error((await answer.json()).error.message);
      let words = "";
      for await (const some of readWords(answer.body!)) change(key, { words: (words += some), state: "writing" });
      change(key, { state: "whole" });
    } catch (error) {
      const problem = error instanceof Error ? error.message : String(error);
      change(key, signal.aborted ? { state: "stopped" } : { state: "failed", problem });
    }
    setAsking(false);
  }

  return { turns, isAsking, ask, stop: () => stopper.current?.abort(), clear: () => setTurns([]) };
}
