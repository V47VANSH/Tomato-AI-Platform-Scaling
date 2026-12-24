import { ButtonLink } from "@/components/button";
import { Centre } from "@/components/centre";

export default function NotFound() {
  return (
    <Centre title="There is no such page" about="Or it belongs to a team that you are not in.">
      <ButtonLink href="/">Back to my teams</ButtonLink>
    </Centre>
  );
}
