"use server";

import type { Trace } from "@/control-plane/schema";
import { findTrace } from "@/gateway/find-trace";

/** What the platform wrote down about a request: the exact cost, and every model that was asked. */
export async function lookUp(team: string, request: string): Promise<Trace | null> {
  return findTrace(team, request);
}
