import type { Metadata } from "next";

import { signOutHere } from "@/app/sign-in/actions";
import { Button } from "@/components/button";
import { Centre } from "@/components/centre";
import { readMe } from "@/control-plane/frame";
import { controlPlane } from "@/control-plane/client";
import { readRefusal } from "@/control-plane/answers";

export const metadata: Metadata = { title: "No team" };

/** Somebody who proved who they are, and may still see nothing. */
export default async function NoAccountPage() {
  const { error } = await (await controlPlane()).GET("/api/me");
  const why = error ? readRefusal(error).detail : await describeEmptyAccount();
  return (
    <Centre title="Nothing to see yet" about={why}>
      <form action={signOutHere}>
        <Button type="submit">Sign out</Button>
      </form>
    </Centre>
  );
}

async function describeEmptyAccount(): Promise<string> {
  const { email, teams } = await readMe();
  return teams.length > 0
    ? "Your account works again. Open the console from its start page."
    : `You signed in as ${email}, but you are in no team. An admin of your team can add you.`;
}
