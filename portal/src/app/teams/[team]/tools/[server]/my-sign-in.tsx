import { signIn, signOut } from "@/app/teams/[team]/tools/actions";
import { Card } from "@/components/card";
import { FormDialog } from "@/components/dialog";
import { Form } from "@/components/form";
import type { ToolServer } from "@/control-plane/schema";

/** At this server everybody works with their own account. Here somebody connects theirs. */
export function MySignIn({ server, team, mayUse }: { server: ToolServer; team: string; mayUse: boolean }) {
  const path = { team_id: team, server_id: server.id };
  if (server.is_signed_in) {
    return (
      <Card
        title="Your account there"
        about="You are signed in. Tools that you or your programs call here do it under your own name."
        actions={
          <FormDialog
            open="Sign out"
            title={`Sign out of ${server.name}?`}
            about="Your keys cannot use its tools any more, half a minute later at most. That place still lists us as allowed, until you remove us there."
            change={signOut.bind(null, path)}
            submit="Sign out"
          />
        }
      />
    );
  }
  return (
    <Card
      title="Your account there"
      about="Everybody uses these tools under their own name. You sign in once, at that place, and we never see your password."
    >
      {mayUse ? (
        <Form change={signIn.bind(null, path)} submit="Sign in">
          <p>You come back here afterwards.</p>
        </Form>
      ) : (
        <p>Your role may not use tools.</p>
      )}
    </Card>
  );
}
