import { expect, test } from "vitest";

import { isFromOurPage } from "@/session/our-page";

test.each<[Record<string, string>, boolean]>([
  [{ origin: "http://localhost:3000", host: "localhost:3000" }, true],
  [
    { origin: "https://console.tomato.example", host: "10.0.0.7:3000", "x-forwarded-host": "console.tomato.example" },
    true,
  ],
  [{ origin: "https://evil.example", host: "console.tomato.example" }, false],
  [{ origin: "https://console.tomato.example.evil.example", host: "console.tomato.example" }, false],
  [{ origin: "http://localhost:4000", host: "localhost:3000" }, false],
  [{ origin: "null", host: "localhost:3000" }, false], // what a browser sends for a page inside a closed frame
  [{ host: "localhost:3000" }, false], // no browser
  [{}, false],
])("%j: %s", (headers, isOurs) => {
  expect(isFromOurPage(new Headers(headers))).toBe(isOurs);
});
