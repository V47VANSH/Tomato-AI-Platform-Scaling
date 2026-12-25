/** Tables to download. The control plane writes them and decides who gets them; this only passes them on. */

import { SIGN_IN } from "@/session/doors";
import { findSession } from "@/session/current";
import { settings } from "@/settings";

const LONGEST_WAIT = 30_000;

type Address = { params: Promise<{ team: string; what: string }> };

const isId = (text: string) => /^[0-9a-f-]{36}$/.test(text);

export async function GET(request: Request, { params }: Address): Promise<Response> {
  const { team, what } = await params;
  const session = await findSession();
  if (!session) return new Response(null, { status: 303, headers: { Location: `${SIGN_IN}?why=ended` } });
  const path = isId(team) ? pathOf(team, what) : undefined;
  if (!path) return new Response("There is no such table.", { status: 404 });
  const { search } = new URL(request.url);
  let answer: Response;
  try {
    answer = await fetch(`${settings.controlPlane}${path}${search}`, {
      headers: { Authorization: `Bearer ${session.accessToken}` },
      cache: "no-store",
      signal: AbortSignal.timeout(LONGEST_WAIT),
    });
  } catch {
    return new Response("The platform does not answer. Please try it again.", { status: 502 });
  }
  if (!answer.ok)
    return new Response("You may not have this table, or it cannot be made now.", { status: answer.status });
  const headers = new Headers({ "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff" });
  for (const name of ["content-type", "content-disposition"]) {
    const value = answer.headers.get(name);
    if (value) headers.set(name, value);
  }
  return new Response(answer.body, { headers });
}

function pathOf(team: string, what: string): string | undefined {
  switch (what) {
    case "numbers":
    case "requests":
    case "audit-log":
      return `/api/teams/${team}/downloads/${what}`;
    case "numbers-of-all":
      return "/api/platform/downloads/numbers";
  }
}
