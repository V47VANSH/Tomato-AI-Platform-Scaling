import type { Metadata } from "next";
import { redirect } from "next/navigation";

import { ButtonLink } from "@/components/button";
import { Centre } from "@/components/centre";
import { readRefusal } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";

export const metadata: Metadata = { title: "Signed in" };

type Address = { searchParams: Promise<{ state?: string; code?: string; iss?: string; error?: string }> };

/** People come back here after they have signed in at a tool server. The other side has put its answer into the address. */
export default async function SignedInPage({ searchParams }: Address) {
  const { state = "", code, iss = "", error } = await searchParams;
  const team_id = state.split(".")[0] ?? ""; // we have put it there ourselves
  if (!code) {
    const why =
      error === "access_denied" ? "You did not allow it, so nothing has changed." : "That place sent no answer.";
    return <NotSignedIn why={why} />;
  }
  const api = await controlPlane();
  const answer = await api.POST("/api/teams/{team_id}/tool-sign-ins", {
    params: { path: { team_id } },
    body: { state, code, issuer: iss },
  });
  if (!answer.data) return <NotSignedIn why={readRefusal(answer.error).detail} />;
  const path = { team_id, server_id: answer.data.server_id };
  await lookIfNew(path);
  redirect(`/teams/${team_id}/tools/${path.server_id}`);
}

/** The first one who signs in at a new server wants to see its tools. For everybody else this does nothing. */
async function lookIfNew(path: { team_id: string; server_id: string }) {
  const api = await controlPlane();
  const { data } = await api.GET("/api/teams/{team_id}/tool-servers", { params: { path } });
  const server = data?.find((one) => one.id === path.server_id);
  if (server?.is_ours && server.tools.length === 0)
    await api.POST("/api/teams/{team_id}/tool-servers/{server_id}/look", { params: { path } });
}

function NotSignedIn({ why }: { why: string }) {
  return (
    <Centre title="You are not signed in there" about={why}>
      <ButtonLink href="/">Back to the console</ButtonLink>
    </Centre>
  );
}
