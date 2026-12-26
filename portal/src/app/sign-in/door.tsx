import type { LucideIcon } from "lucide-react";

export const doorLook =
  "border-line hover:bg-raised flex w-full items-center gap-3 rounded-xl border p-3 text-left transition disabled:cursor-not-allowed disabled:opacity-50";

/** What stands on one of the large buttons of the sign-in page. */
export function DoorWords({ Icon, name, about }: { Icon: LucideIcon; name: string; about: string }) {
  return (
    <>
      <Icon className="text-accent size-5 shrink-0" aria-hidden="true" />
      <span>
        <span className="block font-medium">{name}</span>
        <span className="text-muted block text-xs">{about}</span>
      </span>
    </>
  );
}
