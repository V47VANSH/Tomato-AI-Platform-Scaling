import { Notice } from "@/components/notice";
import type { Frame } from "@/control-plane/schema";
import { day } from "@/words/times";

/**
 * The Platform team can make anybody an admin of any team. Nobody can prevent that, so the team's admins are told, on
 * the first page they see and on the one with the people.
 */
export function AdminsFromThePlatform({ frame }: { frame: Frame }) {
  return frame.admins_from_the_platform.map(({ person, at }) => (
    <Notice key={person + at} kind="warning">
      The Platform team made <strong>{person}</strong> an admin of this team on {day(at)}. If you do not know why, ask
      them.
    </Notice>
  ));
}
