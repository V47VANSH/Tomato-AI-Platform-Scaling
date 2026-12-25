import { createHmac, timingSafeEqual } from "node:crypto";

/**
 * Who a visitor of the support chat is. In real use, Tomato's app would know it from its own login. Here it is in a
 * cookie with a signature, so nobody can make themselves another customer by changing it.
 */
export type Visitor = { customer: string; who: string };

export const VISITOR_COOKIE = "tomato-visitor";

export function visitorCookie(visitor: Visitor, key: string, isEncrypted: boolean) {
  const content = Buffer.from(JSON.stringify(visitor)).toString("base64url");
  return {
    name: VISITOR_COOKIE,
    value: `${content}.${sign(content, key)}`,
    httpOnly: true, // no script on the page can read it
    sameSite: "lax",
    secure: isEncrypted,
    path: "/support",
    maxAge: 24 * 60 * 60, // seconds
  } as const;
}

/** Null if there is none, or if we have not written it. */
export function readVisitor(text: string | undefined, key: string): Visitor | null {
  const [content, signature] = (text ?? "").split(".");
  if (!content || !signature) return null;
  const [given, right] = [Buffer.from(signature), Buffer.from(sign(content, key))];
  if (given.length !== right.length || !timingSafeEqual(given, right)) return null;
  return JSON.parse(Buffer.from(content, "base64url").toString("utf8")) as Visitor;
}

function sign(content: string, key: string): string {
  return createHmac("sha256", key).update(`visitor ${content}`).digest("base64url");
}
