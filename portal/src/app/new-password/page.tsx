import type { Metadata } from "next";

import { chooseNewPassword } from "@/app/new-password/actions";
import { NewPasswordForm } from "@/app/new-password/form";
import { Centre } from "@/components/centre";
import { currentSession } from "@/session/current";

export const metadata: Metadata = { title: "New password" };

export default async function NewPasswordPage({ searchParams }: { searchParams: Promise<{ why?: string }> }) {
  await currentSession();
  const isTemporary = (await searchParams).why === "temporary";
  return (
    <Centre
      title="Choose a new password"
      about={
        isTemporary
          ? "Your password was made by somebody else. Choose one that only you know."
          : "You stay signed in here. Everywhere else you will be signed out."
      }
    >
      <NewPasswordForm change={chooseNewPassword} />
    </Centre>
  );
}
