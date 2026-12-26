import {
  askForApproval,
  changeAccount,
  replaceHeaders,
  replaceKey,
  setDataLevel,
  switchAccount,
  takeBackApproval,
} from "@/app/teams/[team]/providers/actions";
import { AddressFields, DataLevelField, HeadersField, KeyField } from "@/app/teams/[team]/providers/fields";
import { FormDialog } from "@/components/dialog";
import { TextArea } from "@/components/field";
import type { ProviderAccount, Vendor } from "@/control-plane/schema";

export type May = {
  prepare: boolean; // add, change what is not approved, and ask for the approval
  manage: boolean; // switch it off, and replace its key
  price: boolean;
  runPlatform: boolean; // as the Platform team, for an account of any team
};

export function AccountActions({ account, vendor, may }: { account: ProviderAccount; vendor?: Vendor; may: May }) {
  const path = { team_id: account.team_id, account_id: account.id };
  const { name, is_approved, is_custom, enabled } = account;
  const waits = account.models.filter((model) => !model.is_approved).length; // for somebody who asks for them
  return (
    <>
      {may.prepare && waits > 0 && (
        <FormDialog
          open="Ask for approval"
          look="main"
          title={is_approved ? `Approve ${waits} more of ${name}?` : `Approve ${name}?`}
          about="Somebody of the Platform team decides, and it cannot be you. Until then nobody can change it."
          change={askForApproval.bind(null, path)}
          submit="Ask"
        >
          <TextArea label="Why" name="note" rows={3} maxLength={1000} required />
        </FormDialog>
      )}
      {may.prepare && !is_approved && (
        <FormDialog
          open="Change"
          title={`Change ${name}`}
          about="With another address, please enter its key and its headers again."
          change={changeAccount.bind(null, path)}
          submit="Save"
        >
          <AddressFields vendor={vendor} account={account} />
          <KeyField hint="Empty: the key stays as it is." />
          <HeadersField hint="Empty: they stay as they are." />
        </FormDialog>
      )}
      {may.manage && (
        <>
          <FormDialog
            open="New key"
            title={`A new key for ${name}`}
            about="It counts from the next second. Nobody can read it again, not even here."
            change={replaceKey.bind(null, path)}
            submit="Save"
          >
            <KeyField hint="Empty: the server needs no key." />
          </FormDialog>
          <FormDialog
            open="Headers"
            title={`More headers for ${name}`}
            about="They take the place of all that it has now."
            change={replaceHeaders.bind(null, path)}
            submit="Save"
          >
            <HeadersField hint="One on each line. Empty: none." />
          </FormDialog>
        </>
      )}
      {may.runPlatform && is_approved && (
        <FormDialog
          open="Data level"
          title={`What may be sent to ${name}?`}
          change={setDataLevel.bind(null, path)}
          submit="Save"
        >
          <DataLevelField chosen={account.data_level} />
        </FormDialog>
      )}
      {may.runPlatform && is_custom && is_approved && (
        <FormDialog
          open="Take back approval"
          look="danger"
          title={`Take back the approval of ${name}?`}
          about="Within a second nobody can use it. Virtual models go on with their other models. Somebody can ask for the approval again."
          change={takeBackApproval.bind(null, path)}
          submit="Take it back"
          isDanger
        />
      )}
      {may.manage && (is_approved || !enabled) && (
        <FormDialog
          open={enabled ? "Switch off" : "Switch on"}
          look={enabled ? "danger" : "plain"}
          title={`Switch ${name} ${enabled ? "off" : "on"}?`}
          about={
            enabled
              ? "Within a second nobody can ask its models. Virtual models go on with their other models."
              : "Within a second its models can be asked again."
          }
          change={switchAccount.bind(null, path, !enabled)}
          submit={enabled ? "Switch off" : "Switch on"}
          isDanger={enabled}
        />
      )}
    </>
  );
}
