import { Notice } from "@/components/notice";
import { settings } from "@/settings";

/** Tells people who should try the platform where its test logins are written down. Only if this installation has some. */
export function TestLogins() {
  if (!settings.testLoginsAt) return null;
  return (
    <Notice>
      The test credentials are in the{" "}
      <a href={settings.testLoginsAt} target="_blank" rel="noreferrer" className="underline">
        README of the code repository
      </a>
      .
    </Notice>
  );
}
