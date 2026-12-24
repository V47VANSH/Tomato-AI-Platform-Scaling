import type { Metadata } from "next";

import { SignInForm } from "@/app/sign-in/form";
import { Centre } from "@/components/centre";
import { Notice } from "@/components/notice";
import { readNext } from "@/session/doors";
import { settings } from "@/settings";

export const metadata: Metadata = { title: "Sign in" };

type Parts = { searchParams: Promise<{ next?: string; why?: string }> };

export default async function SignInPage({ searchParams }: Parts) {
  const { next, why } = await searchParams;
  return (
    <Centre title="Tomato AI Platform" about="Sign in with your work account.">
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
        <SignInForm next={readNext(next)} />
        <p className="text-muted text-xs">No account, or a forgotten password? A platform admin can help you.</p>
      </div>
    </Centre>
  );
}
