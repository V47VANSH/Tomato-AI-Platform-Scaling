/** Where somebody may go without a session, and where they were going when they had none. */

export const SIGN_IN = "/sign-in";

export function isOpen(path: string): boolean {
  // The last one tells tool servers who we are, when somebody signs in there.
  return path === SIGN_IN || path === "/health" || path === "/tools/about-us.json";
}

/**
 * The page to open after signing in. Only a path of ours: "//evil.example" and "/\evil.example" look like one, but a
 * browser reads them as another website.
 */
export function readNext(next: string | null | undefined): string {
  const isOurs = !!next && /^\/(?![/\\])/.test(next); // "/teams/1/overview", not "//evil.example"
  return isOurs ? next : "/";
}

export function signInAddress(next: string): string {
  const path = readNext(next);
  return path === "/" ? SIGN_IN : `${SIGN_IN}?next=${encodeURIComponent(path)}`;
}
