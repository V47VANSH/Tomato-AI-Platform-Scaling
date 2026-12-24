/** What a browser may do with our pages, whatever somebody manages to write into one. */

export const SAFETY_HEADERS = {
  "X-Content-Type-Options": "nosniff",
  "X-Frame-Options": "DENY", // no other website can show the console inside its own page and catch the clicks
  "Referrer-Policy": "same-origin", // other websites do not learn which team or trace somebody was looking at
  "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
  "Strict-Transport-Security": "max-age=31536000", // a browser ignores it when the page came without https
  "Cache-Control": "private, no-store",
};

/** Only scripts that carry the number of this one answer run. Whoever smuggles one in cannot know it. */
export function contentRules(nonce: string): string {
  // While we develop, React explains errors with a function that needs "eval". Never in the image.
  const forDevelopment = process.env.NODE_ENV === "development" ? " 'unsafe-eval'" : "";
  return [
    "default-src 'self'",
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${forDevelopment}`,
    "style-src 'self' 'unsafe-inline'", // widths of bars. A style can load nothing from elsewhere: see the next lines
    "img-src 'self' data:",
    "font-src 'self'",
    "connect-src 'self'",
    "object-src 'none'",
    "base-uri 'none'",
    "form-action 'self'",
    "frame-ancestors 'none'",
  ].join("; ");
}
