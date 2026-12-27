import type { Metadata } from "next";

import { SignInForm } from "@/app/sign-in/form";
import { SupportDoor } from "@/app/sign-in/support-door";
import { VisitorButtons } from "@/app/sign-in/visitor-buttons";
import { Centre } from "@/components/centre";
import { Notice } from "@/components/notice";
import { TestLogins } from "@/components/test-logins";
import { readNext } from "@/session/doors";
import { settings } from "@/settings";

export const metadata: Metadata = { title: "Sign in" };

type Parts = { searchParams: Promise<{ next?: string; why?: string }> };

export default async function SignInPage({ searchParams }: Parts) {
  const { next, why } = await searchParams;
  return (
    <Centre
      title="Tomato AI Platform"
      about={settings.visitors ? "Try it with one click, or sign in." : "Sign in with your work account."}
    >
      <div className="grid gap-4">
        {!settings.hasLoginService && (
          <Notice kind="warning">
            No login service is set up on this computer. To try the console without an account, start the platform with
            the pretend one:
            <code className="mt-2 block font-mono text-xs break-words">
              docker compose --env-file .env --env-file tests/pretend-login.env up -d --wait
            </code>
          </Notice>
        )}
        {why === "ended" && <Notice>Your session has ended. Please sign in again.</Notice>}
        {why === "changed" && <Notice>Your password is changed. Please sign in with the new one.</Notice>}
        {settings.hasSupportChat && <SupportDoor />}
        {settings.visitors && (
          <>
            <VisitorButtons note={settings.visitorNote} />
            <p className="text-muted before:bg-line after:bg-line flex items-center gap-3 text-xs before:h-px before:flex-1 after:h-px after:flex-1">
              or with a work account
            </p>
          </>
        )}
        <TestLogins />
        <SignInForm next={readNext(next)} hasFocus={!settings.visitors} />
        <p className="text-muted text-xs">No account, or a forgotten password? A platform admin can help you.</p>
      </div>
    </Centre>
  );
}
