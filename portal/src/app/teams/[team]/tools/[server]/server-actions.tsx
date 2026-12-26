import {
  askForApproval,
  changeServer,
  changeVirtualServer,
  lookAgain,
  removeServer,
  replaceClient,
  replaceDocument,
  replaceHeaders,
  replaceKey,
  setDataLevel,
  setResultLevel,
  switchServer,
  takeBackApproval,
} from "@/app/teams/[team]/tools/actions";
import {
  ChoiceOfTools,
  ClientFields,
  DescriptionField,
  DocumentField,
  ServerFields,
} from "@/app/teams/[team]/tools/fields";
import { DataLevelField, HeadersField, KeyField } from "@/app/teams/[team]/providers/fields";
import { FormDialog } from "@/components/dialog";
import { Choice, TextArea } from "@/components/field";
import type { ToolServer } from "@/control-plane/schema";
import { DATA_LEVELS } from "@/words/providers";
import { stateOfTool } from "@/words/tools";

export type May = {
  prepare: boolean; // add, look, choose tools, and ask for their approval
  manage: boolean; // switch it off, replace its key, remove it
  runPlatform: boolean; // as the Platform team, for a server of any team
};

type Parts = { server: ToolServer; choosable: ToolServer[]; may: May };

export function ServerActions({ server, choosable, may }: Parts) {
  const path = { team_id: server.team_id, server_id: server.id };
  return (
    <>
      {server.kind === "virtual" ? (
        may.prepare && (
          <FormDialog
            open="Change"
            title={`Change ${server.name}`}
            change={changeVirtualServer.bind(null, path)}
            submit="Save"
          >
            <DescriptionField text={server.description} />
            <ChoiceOfTools servers={choosable} chosen={server} />
          </FormDialog>
        )
      ) : (
        <RemoteServer server={server} may={may} />
      )}
      {may.manage && (
        <>
          <FormDialog
            open={server.enabled ? "Switch off" : "Switch on"}
            look={server.enabled ? "danger" : "plain"}
            title={`Switch ${server.name} ${server.enabled ? "off" : "on"}?`}
            about={
              server.enabled
                ? "Within a second nobody can use its tools, also not through a virtual MCP server."
                : "Within a second its tools can be used again."
            }
            change={switchServer.bind(null, path, !server.enabled)}
            submit={server.enabled ? "Switch off" : "Switch on"}
            isDanger={server.enabled}
          />
          <FormDialog
            open="Remove"
            look="danger"
            title={`Remove ${server.name}?`}
            about="With its tools, and with everybody's access to them. This cannot be undone."
            change={removeServer.bind(null, path)}
            submit="Remove"
            isDanger
          />
        </>
      )}
    </>
  );
}

function RemoteServer({ server, may }: { server: ToolServer; may: May }) {
  const path = { team_id: server.team_id, server_id: server.id };
  const waiting = server.tools.filter((tool) => stateOfTool(tool).word === "not approved yet").length;
  return (
    <>
      {may.prepare && waiting > 0 && (
        <FormDialog
          open="Ask for approval"
          look="main"
          title={`Approve ${waiting} ${waiting === 1 ? "tool" : "tools"} of ${server.name}?`}
          about="Somebody of the Platform team decides, and it cannot be you. Until then nobody can change the server."
          change={askForApproval.bind(null, path)}
          submit="Ask"
        >
          <TextArea label="Why" name="note" rows={3} maxLength={1000} required />
        </FormDialog>
      )}
      {may.prepare && server.kind === "openapi" && (
        <FormDialog
          open="New document"
          title={`A new document for ${server.name}`}
          about="New tools are off at first. One that has changed waits for approval again."
          change={replaceDocument.bind(null, path)}
          submit="Read it"
        >
          <DocumentField />
        </FormDialog>
      )}
      {may.prepare && server.kind === "remote" && (
        <FormDialog
          open="Look again"
          title={`Ask ${server.name} for its tools?`}
          about="New tools are off at first. One that has changed waits for approval again."
          change={lookAgain.bind(null, path)}
          submit="Look"
        />
      )}
      {may.prepare && !server.is_approved && (
        <FormDialog
          open="Change"
          title={`Change ${server.name}`}
          about="With another address, please enter its key and its headers again."
          change={changeServer.bind(null, path)}
          submit="Save"
        >
          <ServerFields server={server} />
        </FormDialog>
      )}
      {may.manage && (
        <>
          <FormDialog
            open="New key"
            title={`A new key for ${server.name}`}
            about="It counts from the next second. Nobody can read it again, not even here."
            change={replaceKey.bind(null, path)}
            submit="Save"
          >
            <KeyField hint="Empty: the server needs no key." />
          </FormDialog>
          {server.sign_in === "person" && (
            <FormDialog
              open="Client id"
              title={`Who we are at ${server.name}`}
              about="For signing in there. It counts for whoever signs in from now on."
              change={replaceClient.bind(null, path)}
              submit="Save"
            >
              <ClientFields hint="Empty: we introduce ourselves." />
            </FormDialog>
          )}
          <FormDialog
            open="Headers"
            title={`More headers for ${server.name}`}
            about="They take the place of all that it has now."
            change={replaceHeaders.bind(null, path)}
            submit="Save"
          >
            <HeadersField hint="One on each line. Empty: none." />
          </FormDialog>
        </>
      )}
      {may.manage && (
        <FormDialog
          open="Its answers"
          title={`How sensitive is what ${server.name} answers?`}
          about="Only models that may get such data will read it, for the rest of the conversation."
          change={setResultLevel.bind(null, path)}
          submit="Save"
        >
          <Choice label="Its answers are" name="result_level" defaultValue={server.result_level ?? ""}>
            <option value="">Nobody has said it: like any other text</option>
            {Object.entries(DATA_LEVELS).map(([level, { about }]) => (
              <option key={level} value={level}>
                {about}
              </option>
            ))}
          </Choice>
        </FormDialog>
      )}
      {may.runPlatform && server.is_approved && (
        <>
          <FormDialog
            open="Data level"
            title={`What may be sent to ${server.name}?`}
            change={setDataLevel.bind(null, path)}
            submit="Save"
          >
            <DataLevelField chosen={server.data_level} />
          </FormDialog>
          <FormDialog
            open="Take back approval"
            look="danger"
            title={`Take back the approval of ${server.name}?`}
            about="Within a second nobody can use its tools. Somebody can ask for the approval again."
            change={takeBackApproval.bind(null, path)}
            submit="Take it back"
            isDanger
          />
        </>
      )}
    </>
  );
}
