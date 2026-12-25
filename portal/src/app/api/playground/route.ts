/** The playground's way to the gateway. The page sends a question, and the answer comes back word by word. */

import { askGateway, type Question } from "@/gateway/ask";
import { findSession } from "@/session/current";
import { isFromOurPage } from "@/session/our-page";

/** What the page of the playground sends. */
export type Wish = { team: string; conversation: string; question: Question };

const LARGEST_QUESTION = 1_000_000; // bytes. A long conversation has some ten thousand
const SHOWN = ["x-request-id", "x-tomato-provider", "x-tomato-model"];

export async function POST(request: Request): Promise<Response> {
  if (!isFromOurPage(request.headers)) return refuse(403, "Only the console itself can ask here.");
  const session = await findSession();
  if (!session) return refuse(401, "Your session has ended. Please sign in again.");
  const wish = await readWish(request);
  if (!wish) return refuse(400, "This is not a question, or it is too long.");

  const question = { ...wish.question, stream: true };
  const headers = { "X-Tomato-Session": wish.conversation };
  let answer: Response;
  try {
    // The signal: when somebody presses Stop or closes the page, the gateway stops the provider too.
    answer = await askGateway(session, wish.team, question, request.signal, headers);
  } catch {
    return refuse(502, "The gateway does not answer.");
  }
  // "no-transform": or Next.js would collect the words to compress them.
  const given = new Headers({ "Cache-Control": "no-store, no-transform", "X-Accel-Buffering": "no" });
  for (const name of ["content-type", ...SHOWN]) {
    const value = answer.headers.get(name);
    if (value) given.set(name, value);
  }
  return new Response(answer.body, { status: answer.status, headers: given });
}

/** The gateway checks the question itself. Here only the size matters, and that it has the parts we take apart. */
async function readWish(request: Request): Promise<Wish | null> {
  const length = Number(request.headers.get("content-length")); // every browser sends it with a finished text
  if (!length || length > LARGEST_QUESTION) return null;
  const wish = await request.json().catch(() => null);
  const isWhole =
    typeof wish?.team === "string" && typeof wish.conversation === "string" && typeof wish.question === "object";
  return isWhole ? wish : null;
}

/** In the form of the gateway, so that the page has to know only one. */
function refuse(status: number, message: string): Response {
  return Response.json({ error: { message } }, { status });
}
