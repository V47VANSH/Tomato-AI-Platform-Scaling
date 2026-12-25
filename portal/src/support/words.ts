import type { Chat, Order, Refund, Turn } from "@/support/desk";
import type { Tone } from "@/components/badge";

export const REFUNDS: Record<Refund["status"], { word: string; tone: Tone; about: string }> = {
  paid: { word: "refunded", tone: "good", about: "The money arrives in three to five working days." },
  waiting: { word: "being checked", tone: "warning", about: "A person of our team decides. You will see it here." },
  refused: { word: "not possible", tone: "bad", about: "A person of our team has looked at it." },
};

export const ORDERS: Record<Order["status"], string> = {
  on_the_way: "on the way",
  delivered: "delivered",
  cancelled: "cancelled",
};

/** What a visitor can say with one click, as a beginning. */
export const BEGINNINGS: Record<string, string[]> = {
  asha: [
    "The Gulab Jamun was missing from my order.",
    "My Margherita and the Garlic Bread arrived cold.",
    "How long does a refund take?",
  ],
  ravi: ["Where is my order?", "I want my money back for the Veg Thali.", "The Thukpa was the wrong one."],
  meera: ["The Party Biryani and the Kebab Platter were cold.", "The Kulfi was missing."],
};

export type Piece = { turn: Turn; refunds: Refund[] };

/** Each question with the refunds that were asked for because of it. */
export function putTogether({ turns, refunds }: Pick<Chat, "turns" | "refunds">): Piece[] {
  return turns.map((turn, place) => {
    const next = turns[place + 1];
    const isOfTurn = ({ created_at }: Refund) =>
      Date.parse(created_at) >= Date.parse(turn.asked_at) &&
      (!next || Date.parse(created_at) < Date.parse(next.asked_at));
    return { turn, refunds: refunds.filter(isOfTurn) };
  });
}

/** While something can still change without the customer doing anything. */
export function isWaiting({ turns, refunds }: Pick<Chat, "turns" | "refunds">): boolean {
  return turns.at(-1)?.status === "working" || refunds.some((refund) => refund.status === "waiting");
}
