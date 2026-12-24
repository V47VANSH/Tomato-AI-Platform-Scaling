import { redirect } from "next/navigation";

import { readMe } from "@/control-plane/frame";

/** The first page after signing in: the overview of the first team. */
export default async function Start() {
  const { teams } = await readMe();
  const first = teams[0];
  redirect(first ? `/teams/${first.id}/overview` : "/no-account");
}
