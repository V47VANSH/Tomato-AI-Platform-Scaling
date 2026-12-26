import "server-only";

import { redirect } from "next/navigation";
import { cache } from "react";

import { look, TEMPORARY_PASSWORD } from "@/control-plane/answers";
import { controlPlane, controlPlaneFor } from "@/control-plane/client";
import type { Frame, Me, Permission } from "@/control-plane/schema";
import type { Session } from "@/session/login-service";

/** Who is signed in, and their teams. Several parts of a page need it, and it is asked for once. */
export const readMe = cache(async (): Promise<Me> => {
  const me = await look((await controlPlane()).GET("/api/me"));
  return me.must_change_password ? redirect(TEMPORARY_PASSWORD) : me;
});

/**
 * Ask it once before the first page. The very first admin gets an account by this question, and whatever a page asks
 * before that is refused. Without an answer the page asks again, and shows what is wrong.
 */
export async function openAccount(session: Session): Promise<Me | undefined> {
  try {
    return (await controlPlaneFor(session).GET("/api/me")).data;
  } catch {
    // The control plane does not answer. The page says so.
    return undefined;
  }
}

/** End the session here too. The login service only stops its renewal, so a copy of it would work for up to an hour. */
export async function endSession(session: Session): Promise<void> {
  try {
    await controlPlaneFor(session).POST("/api/me/sign-out");
  } catch {
    // The control plane does not answer. The person leaves in any case.
  }
}

/** One team, and what this person may do in it. */
export const readFrame = cache(async (team: string): Promise<Frame> =>
  look((await controlPlane()).GET("/api/teams/{team_id}", { params: { path: { team_id: team } } })),
);

/** What this person may do for the whole platform. Nothing, if they are not in the Platform team. */
export const readPlatformRights = cache(async (): Promise<Rights> => {
  const { teams } = await readMe();
  const platform = teams.find((team) => team.is_platform);
  return new Rights(platform ? (await readFrame(platform.id)).permissions : []);
});

/** To show or to leave out a button. The control plane checks each change again: this is only politeness. */
export class Rights {
  constructor(private readonly permissions: readonly Permission[]) {}

  has(permission: Permission): boolean {
    return this.permissions.includes(permission);
  }
}
