import "server-only";

import { controlPlane } from "@/control-plane/client";
import type { Trace } from "@/control-plane/schema";

const LOOKS = 12;
const PAUSE = 400; // ms

/** The trace of a request that was just answered. It arrives about a second later. Null: it did not arrive in time. */
export async function findTrace(team_id: string, request_id: string): Promise<Trace | null> {
  const api = await controlPlane();
  const params = { path: { team_id, request_id } };
  for (let look = 0; look < LOOKS; look++) {
    const { data } = await api.GET("/api/teams/{team_id}/requests/{request_id}", { params });
    if (data) return data;
    await new Promise((resolve) => setTimeout(resolve, PAUSE));
  }
  return null;
}
