import { expect, test } from "vitest";

import { count, duration, exactRupees, readPrice, readRupees, rupees, share, size, typedRupees } from "@/words/numbers";

const rupee = 1_000_000;

test.each([
  [null, "–"],
  [0, "₹0"],
  [1, "₹0.000001"],
  [4_215, "₹0.0042"],
  [999_999, "₹1"],
  [rupee, "₹1.00"],
  [12.5 * rupee, "₹12.50"],
  [999.99 * rupee, "₹999.99"],
  [1250 * rupee, "₹1,250"],
  [99_999 * rupee, "₹99,999"],
  [125_000 * rupee, "₹1.25 L"],
  [9_900_000 * rupee, "₹99 L"],
  [12_500_000 * rupee, "₹1.25 Cr"],
])("%s millionths of a rupee are written %s", (micro, text) => {
  expect(rupees(micro)).toBe(text);
});

test("one request is shown to the last millionth", () => {
  expect(exactRupees(4_215)).toBe("₹0.004215");
});

test.each([
  [undefined, "–"],
  [0, "0"],
  [9_999, "9,999"],
  [12_940, "12.9K"],
  [4_200_000, "4.2M"],
  [1_250_000_000, "1.25B"],
])("%s is written %s", (number, text) => {
  expect(count(number)).toBe(text);
});

test.each([
  [null, "–"],
  [0, "0 ms"],
  [3.24, "3.2 ms"],
  [840.4, "840 ms"],
  [1240, "1.24 s"],
  [59_999, "60 s"],
  [125_000, "2 min 5 s"],
])("%s milliseconds are written %s", (ms, text) => {
  expect(duration(ms)).toBe(text);
});

test.each([
  [0, 0, "–"],
  [0, 10, "0%"],
  [1, 1_000_000, "<0.01%"],
  [4, 1000, "0.4%"],
  [1, 30, "3.3%"],
  [1, 3, "33%"],
  [999_999, 1_000_000, ">99.99%"],
  [999, 1000, "99.9%"],
  [10, 10, "100%"],
])("%i of %i is %s", (part, whole, text) => {
  expect(share(part, whole)).toBe(text);
});

test.each([
  ["500", 500 * rupee],
  ["₹ 500", 500 * rupee],
  ["1,50,000.50", 150_000.5 * rupee],
  ["0.000001", 1],
  ["0", 0],
  // As a float this would be 1073741824100000.1 millionths.
  ["1073741824.1", 1_073_741_824_100_000],
])("somebody typed %s", (text, micro) => {
  expect(readRupees(text)).toBe(micro);
});

test.each(["", " ", "abc", "-5", "1.2.3", "5 000", "1e5", "0.0000001", ",5", "₹"])("%j is not an amount", (text) => {
  expect(readRupees(text)).toBeNull();
});

test("an amount goes into a form and comes back unchanged", () => {
  for (const micro of [0, 1, 500 * rupee, 150_000.5 * rupee]) expect(readRupees(typedRupees(micro))).toBe(micro);
  expect(typedRupees(null)).toBe("");
});

test.each([
  ["27.50", 27.5 * rupee],
  ["1,00,000", 100_000 * rupee],
  ["1,00,000.000001", null], // no model costs that much
  ["free", null],
])("the price %s", (text, micro) => {
  expect(readPrice(text)).toBe(micro);
});

test("the size of a database", () => {
  expect([null, 900, 310 * 1024 ** 2, 1.5 * 1024 ** 3].map(size)).toEqual([
    "unknown",
    "under 1 MB",
    "310 MB",
    "1.5 GB",
  ]);
});
