import "server-only";

import { settings } from "@/settings";
import type { Visitor } from "@/support/visitor";

/**
 * What the support chat asks our own platform, as any app of a team does: with a key, over the public addresses. The key
 * and the passes stay on this side. A browser gets only what is written on the page.
 */

export type Person = { who: string; name: string; about: string };

export type Turn = {
  id: string;
  question: string;
  answer: string | null;
  status: "working" | "done" | "failed";
  asked_at: string;
};

export type Refund = {
  id: string;
  order_number: string;
  items: string[];
  amount_micro_inr: number;
  status: "paid" | "waiting" | "refused";
  why: string;
  note: string;
  created_at: string;
};

export type Order = {
  number: string;
  restaurant: string;
  status: "on_the_way" | "delivered" | "cancelled";
  ordered_at: string;
  items: string[];
  total_micro_inr: number;
};

export type Chat = { name: string; turns: Turn[]; refunds: Refund[]; orders: Order[] };

type Pass = { secret: string; ends_at: string };

/** The words are for the customer. */
export class Closed extends Error {}

const CLOSED = "The support chat is closed at the moment. Please try again later.";
const PATIENCE = 10_000; // milliseconds
const MOST_PASSES = 1000;
const RESERVE = 30_000; // a pass that ends so soon is not used any more

// They work for five minutes. Without this, each look at the page would ask for a new one.
const passes = new Map<string, Pass>();

export async function listPersons(): Promise<Person[]> {
  return ask<Person[]>("GET", "/invented", settings.supportKey);
}

/** Fresh orders for this visitor alone. address: of the browser, to notice somebody who comes a hundred times. */
export async function enter(who: string, address: string): Promise<Visitor> {
  const { customer_id } = await ask<{ customer_id: string }>("POST", "/visits", settings.supportKey, { who, address });
  return { customer: customer_id, who };
}

export async function readChat(visitor: Visitor): Promise<Chat> {
  return ask<Chat>("GET", "/chat", await passFor(visitor));
}

export async function write(visitor: Visitor, message: string): Promise<void> {
  await ask("POST", "/chat", await passFor(visitor), { message });
}

async function passFor({ customer }: Visitor): Promise<string> {
  const known = passes.get(customer);
  if (known && Date.parse(known.ends_at) - Date.now() > RESERVE) return known.secret;
  const wish = { agent: settings.supportAgent, customer_id: customer };
  const pass = await ask<Pass>("POST", "/passes", settings.supportKey, wish);
  if (passes.size >= MOST_PASSES) passes.clear(); // simple, and it costs one more question for each customer
  passes.set(customer, pass);
  return pass.secret;
}

async function ask<Answer>(method: string, path: string, secret: string, body?: object): Promise<Answer> {
  let answer: Response;
  try {
    answer = await fetch(`${settings.gateway}/v1/customers${path}`, {
      method,
      headers: { Authorization: `Bearer ${secret}`, "Content-Type": "application/json" },
      body: body && JSON.stringify(body),
      cache: "no-store",
      signal: AbortSignal.timeout(PATIENCE),
    });
  } catch {
    throw new Closed(CLOSED);
  }
  const text = await answer.text();
  if (answer.ok) return (text ? JSON.parse(text) : null) as Answer;
  // Too many questions, or one before the last was answered: that is for the customer. Everything else is for us.
  if (answer.status === 429 || answer.status === 409) throw new Closed(readMessage(text) ?? CLOSED);
  console.error(JSON.stringify({ message: "the support chat was refused", path, status: answer.status }));
  throw new Closed(CLOSED);
}

function readMessage(text: string): string | undefined {
  try {
    return (JSON.parse(text) as { error?: { message?: string } }).error?.message;
  } catch {
    return undefined;
  }
}
