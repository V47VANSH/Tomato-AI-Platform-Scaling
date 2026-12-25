"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";

const EVERY = 1500; // milliseconds

/** Loads the page again and again, while it shows something that changes by itself. */
export function LookAgain() {
  const router = useRouter();
  useEffect(() => {
    const timer = setInterval(() => router.refresh(), EVERY);
    return () => clearInterval(timer);
  }, [router]);
  return null;
}
