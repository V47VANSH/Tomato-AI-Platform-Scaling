import { Headset } from "lucide-react";
import Link from "next/link";

import { doorLook, DoorWords } from "@/app/sign-in/door";

/** The way to the chat for customers, which needs no account. */
export function SupportDoor() {
  return (
    <Link href="/support" prefetch={false} className={doorLook}>
      <DoorWords Icon={Headset} name="Talk to the refund agent" about="Be a customer whose order went wrong." />
    </Link>
  );
}
