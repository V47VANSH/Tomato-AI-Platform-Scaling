"use client";

import { Button } from "@/components/button";
import { Card } from "@/components/card";
import { NothingHere } from "@/components/nothing-here";

/** One page failed. The menu stays, so everything else can still be used. */
export default function PageFailed({ reset }: { error: Error; reset: () => void }) {
  return (
    <Card>
      <NothingHere title="This page could not be loaded">
        <p>The platform did not answer as it should. LLM requests do not depend on this page.</p>
        <Button className="mt-4" onClick={reset}>
          Try again
        </Button>
      </NothingHere>
    </Card>
  );
}
