import { Card } from "@/components/card";
import { NothingHere } from "@/components/nothing-here";

/** Instead of a page that this person's role does not include. */
export function NoRight({ needed }: { needed: string }) {
  return (
    <Card>
      <NothingHere title="Your role does not include this page">
        It needs the right “{needed}”. An admin of the team can give it to you, under People and roles.
      </NothingHere>
    </Card>
  );
}
