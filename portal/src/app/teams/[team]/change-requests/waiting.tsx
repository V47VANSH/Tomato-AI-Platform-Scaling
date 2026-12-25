import Link from "next/link";

import { Notice } from "@/components/notice";
import { look } from "@/control-plane/answers";
import { controlPlane } from "@/control-plane/client";

/** For the first page of the Platform team: somebody waits for them. */
export async function Waiting({ team }: { team: string }) {
  const requests = await look((await controlPlane()).GET("/api/platform/change-requests"));
  const number = requests.filter((one) => one.status === "waiting").length;
  if (number === 0) return null;
  return (
    <Notice>
      <Link href={`/teams/${team}/change-requests`} prefetch={false} className="font-medium underline">
        {number === 1 ? "One change request waits" : `${number} change requests wait`} for a decision.
      </Link>
    </Notice>
  );
}
