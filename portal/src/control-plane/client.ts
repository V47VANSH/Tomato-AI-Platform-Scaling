import "server-only";

import createClient, { type Client } from "openapi-fetch";

import type { paths } from "@/control-plane/schema";
import { currentSession } from "@/session/current";
import type { Session } from "@/session/login-service";
import { settings } from "@/settings";

const LONGEST_WAIT = 30_000; // the longest report takes less than a second

/**
 * The control plane, asked in the name of whoever is looking at this page. It decides what they may see and change; the
 * console only leaves out what would be refused anyway.
 *
 * Addresses, fields and answers are checked against contracts/control-plane.openapi.json when the console is built.
 */
export async function controlPlane(): Promise<Client<paths>> {
  return controlPlaneFor(await currentSession());
}

export function controlPlaneFor(session: Session): Client<paths> {
  return createClient<paths>({
    baseUrl: settings.controlPlane,
    headers: { Authorization: `Bearer ${session.accessToken}` },
    cache: "no-store",
    fetch: (request) => fetch(request, { signal: AbortSignal.timeout(LONGEST_WAIT) }),
  });
}
