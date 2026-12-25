/**
 * Whether one of our own pages sent this. Another website can make a browser send something here, and the browser may
 * add the cookie of somebody who is signed in. But it also says from which website it comes, and no page can change that.
 */
export function isFromOurPage(headers: Headers): boolean {
  const origin = headers.get("origin"); // "https://console.tomato.example"
  const host = headers.get("x-forwarded-host") ?? headers.get("host"); // the first one if a proxy stands before us
  return !!origin && !!host && URL.canParse(origin) && new URL(origin).host === host;
}
