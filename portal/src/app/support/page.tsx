import type { Metadata } from "next";
import { cookies } from "next/headers";
import Link from "next/link";
import type { ReactNode } from "react";

import { enterAs, leave } from "@/app/support/actions";
import { MessageBox } from "@/app/support/message-box";
import { Badge } from "@/components/badge";
import { Button } from "@/components/button";
import { Logo } from "@/components/logo";
import { LookAgain } from "@/components/look-again";
import { Notice } from "@/components/notice";
import { TestLogins } from "@/components/test-logins";
import { settings } from "@/settings";
import { type Chat, Closed, listPersons, type Order, type Person, readChat, type Refund } from "@/support/desk";
import { readVisitor, VISITOR_COOKIE, type Visitor } from "@/support/visitor";
import { BEGINNINGS, isWaiting, ORDERS, type Piece, putTogether, REFUNDS } from "@/support/words";
import { exactRupees } from "@/words/numbers";
import { clock, shortDay } from "@/words/times";

export const metadata: Metadata = { title: { absolute: "Help with your order · Tomato" } };

type Address = { searchParams: Promise<{ problem?: string | string[] }> };

/** The chat for customers. It is an app of its own that uses the platform like every other, and not a part of the console. */
export default async function SupportPage({ searchParams }: Address) {
  const { problem } = await searchParams;
  if (!settings.hasSupportChat) return <ClosedPage words="The support chat is not set up here." />;
  const visitor = readVisitor((await cookies()).get(VISITOR_COOKIE)?.value, settings.supportKey);
  const found = await lookUp(visitor);
  if ("closed" in found) return <ClosedPage words={found.closed} canLeave={visitor !== null} />;
  if (visitor && "chat" in found) return <Conversation visitor={visitor} chat={found.chat} />;
  return <Entrance persons={found.persons ?? []} problem={typeof problem === "string" ? problem : ""} />;
}

type Found = { chat: Chat; persons?: undefined } | { persons: Person[] } | { closed: string };

async function lookUp(visitor: Visitor | null): Promise<Found> {
  try {
    return visitor ? { chat: await readChat(visitor) } : { persons: await listPersons() };
  } catch (error) {
    if (error instanceof Closed) return { closed: error.message };
    throw error;
  }
}

function Frame({ actions, children }: { actions?: ReactNode; children: ReactNode }) {
  return (
    <div className="mx-auto flex min-h-dvh max-w-5xl flex-col px-4">
      <header className="flex items-center justify-between gap-4 py-4">
        <p className="flex items-center gap-2.5 text-base font-semibold tracking-tight">
          <Logo size={28} />
          Tomato help
        </p>
        {actions}
      </header>
      {children}
    </div>
  );
}

function ClosedPage({ words, canLeave }: { words: string; canLeave?: boolean }) {
  return (
    <Frame>
      <main className="grid flex-1 content-center justify-items-center gap-4 pb-24 text-center">
        <h1 className="text-xl font-semibold tracking-tight">We cannot help right now</h1>
        <p className="text-muted">{words}</p>
        {canLeave && <LeaveButton>Begin again</LeaveButton>}
      </main>
    </Frame>
  );
}

function LeaveButton({ children }: { children: ReactNode }) {
  return (
    <form action={leave}>
      <Button type="submit" look="quiet">
        {children}
      </Button>
    </form>
  );
}

/** In real use the customer has signed in to the app. Here a visitor chooses who they are. */
function Entrance({ persons, problem }: { persons: Person[]; problem: string }) {
  return (
    <Frame>
      <main className="mx-auto grid w-full max-w-xl flex-1 content-center gap-6 pb-24">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Something wrong with your order?</h1>
          <p className="text-muted mt-2 text-pretty">
            This is a demonstration. Choose a customer: all people, orders and refunds here are invented, and you get
            orders of your own.
          </p>
        </div>
        {problem && <Notice kind="warning">{problem}</Notice>}
        <ul className="grid gap-3">
          {persons.map(({ who, name, about }) => (
            <li key={who}>
              <form action={enterAs.bind(null, who)}>
                <button className="border-line bg-surface hover:border-accent flex w-full items-center gap-4 rounded-2xl border p-4 text-left transition">
                  <Initial name={name} />
                  <span>
                    <span className="block font-medium">Go on as {name}</span>
                    <span className="text-muted">{about}</span>
                  </span>
                </button>
              </form>
            </li>
          ))}
        </ul>
        <TestLogins />
        <p className="text-muted text-xs">
          Please do not write anything personal about yourself. An AI answers here. Employees follow each request in the{" "}
          <Link href="/" prefetch={false} className="underline">
            console
          </Link>
          .
        </p>
      </main>
    </Frame>
  );
}

function Initial({ name }: { name: string }) {
  return (
    <span
      aria-hidden="true"
      className="bg-accent-soft text-accent grid size-10 shrink-0 place-items-center rounded-full font-semibold"
    >
      {name[0]}
    </span>
  );
}

function Conversation({ visitor, chat }: { visitor: Visitor; chat: Chat }) {
  const isBusy = chat.turns.at(-1)?.status === "working";
  return (
    <Frame actions={<LeaveButton>Be somebody else</LeaveButton>}>
      {isWaiting(chat) && <LookAgain />}
      <div className="grid flex-1 gap-8 pb-6 lg:grid-cols-[1fr_20rem]">
        <main className="flex min-w-0 flex-col gap-6">
          <h1 className="sr-only">Chat about your orders</h1>
          <ol className="grid flex-1 content-start gap-5" aria-live="polite">
            <li>
              <Said>Hello {chat.name}! I am Tomato&apos;s AI assistant. What can I do for you?</Said>
            </li>
            {putTogether(chat).map((piece) => (
              <Exchange key={piece.turn.id} piece={piece} />
            ))}
          </ol>
          <MessageBox beginnings={chat.turns.length === 0 ? (BEGINNINGS[visitor.who] ?? []) : []} isBusy={isBusy} />
        </main>
        <Orders orders={chat.orders} />
      </div>
    </Frame>
  );
}

function Said({ children }: { children: ReactNode }) {
  return (
    <div className="border-line bg-surface w-fit max-w-[85%] rounded-2xl rounded-tl-sm border px-4 py-2.5 break-words whitespace-pre-wrap">
      {children}
    </div>
  );
}

function Exchange({ piece: { turn, refunds } }: { piece: Piece }) {
  return (
    <li className="grid gap-3">
      <div className="bg-accent-fill ml-auto w-fit max-w-[85%] rounded-2xl rounded-tr-sm px-4 py-2.5 break-words whitespace-pre-wrap text-white">
        {turn.question}
      </div>
      {turn.status === "working" ? (
        <p role="status" className="text-muted animate-pulse px-1">
          Looking at it…
        </p>
      ) : (
        <Said>{turn.answer ?? "I am sorry, something went wrong on our side. Please write it once more."}</Said>
      )}
      {refunds.map((refund) => (
        <RefundCard key={refund.id} refund={refund} />
      ))}
    </li>
  );
}

function RefundCard({ refund }: { refund: Refund }) {
  const { word, tone, about } = REFUNDS[refund.status];
  return (
    <section
      aria-label={`Refund for ${refund.order_number}`}
      className="border-line bg-surface grid w-full max-w-sm gap-1.5 rounded-2xl border p-4"
    >
      <div className="flex items-center justify-between gap-3">
        <span className="text-lg font-semibold">{exactRupees(refund.amount_micro_inr)}</span>
        <Badge tone={tone}>{word}</Badge>
      </div>
      <p>{refund.items.join(", ")}</p>
      <p className="text-muted text-xs">
        {refund.order_number}. {refund.note || about}
      </p>
    </section>
  );
}

function Orders({ orders }: { orders: Order[] }) {
  return (
    <aside className="lg:sticky lg:top-4 lg:self-start" aria-label="Your orders">
      <h2 className="font-semibold">Your orders</h2>
      <ul className="mt-3 grid gap-3">
        {orders.map((order) => (
          <li key={order.number} className="border-line bg-surface grid gap-1 rounded-2xl border p-4">
            <div className="flex items-baseline justify-between gap-3">
              <h3 className="font-medium">{order.restaurant}</h3>
              <span>{exactRupees(order.total_micro_inr)}</span>
            </div>
            <p>{order.items.join(", ")}</p>
            <p className="text-muted text-xs">
              {order.number}, {ORDERS[order.status]}, {shortDay(order.ordered_at)} {clock(order.ordered_at)}
            </p>
          </li>
        ))}
      </ul>
    </aside>
  );
}
