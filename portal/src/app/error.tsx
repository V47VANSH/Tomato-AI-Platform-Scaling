"use client";

import { Button } from "@/components/button";
import { Centre } from "@/components/centre";

export default function ConsoleFailed({ reset }: { error: Error; reset: () => void }) {
  return (
    <Centre
      title="The console cannot reach the platform"
      about="LLM requests do not depend on the console: they go on. Please try again in a moment."
    >
      <Button look="main" onClick={reset}>
        Try again
      </Button>
    </Centre>
  );
}
