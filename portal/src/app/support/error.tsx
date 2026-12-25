"use client";

import { Button } from "@/components/button";

/** For customers, so it says nothing about the platform. */
export default function SupportProblem({ reset }: { reset: () => void }) {
  return (
    <main className="grid min-h-dvh content-center justify-items-center gap-4 p-4 text-center">
      <h1 className="text-xl font-semibold tracking-tight">Something went wrong</h1>
      <p className="text-muted">Your messages and refunds are safe. Please try again in a moment.</p>
      <Button look="main" onClick={reset}>
        Try again
      </Button>
    </main>
  );
}
