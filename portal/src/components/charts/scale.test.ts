import { expect, test } from "vitest";

import { chooseTicks, drawLine, findLonely, makeScale } from "@/components/charts/scale";

test.each([
  [4, [0, 1, 2, 3, 4]],
  [5, [0, 2, 4, 6]],
  [100, [0, 25, 50, 75, 100]],
  [1204, [0, 500, 1000, 1500]],
  [0.3, [0, 0.1, 0.2, 0.3]],
])("the highest value is %s", (highest, ticks) => {
  const scale = makeScale(highest);
  expect(scale.ticks.map((tick) => Number(tick.toFixed(6)))).toEqual(ticks);
  expect(scale.top).toBeGreaterThanOrEqual(highest - 1e-9);
});

test.each([
  [1, [0, 1]],
  [3, [0, 1, 2, 3]],
  [9, [0, 5, 10]],
  [90, [0, 50, 100]],
])("nobody can send a quarter of a request: %i", (highest, ticks) => {
  expect(makeScale(highest, { isWhole: true }).ticks).toEqual(ticks);
});

test("every value fits into its chart, and none fills less than half of it", () => {
  for (let highest = 0.001; highest < 1e9; highest *= 1.37) {
    const { top, ticks } = makeScale(highest);
    expect(top).toBeGreaterThanOrEqual(highest * 0.999_99);
    expect(highest / top).toBeGreaterThan(0.5);
    expect(ticks.length).toBeLessThanOrEqual(6);
  }
});

test.each([0, -1, NaN])("without a value above zero there is only a zero: %s", (highest) => {
  expect(makeScale(highest)).toEqual({ top: 1, ticks: [0] });
});

test("the last time always has a name", () => {
  expect([...chooseTicks(24)]).toEqual([23, 19, 15, 11, 7, 3]);
  expect([...chooseTicks(3)]).toEqual([2, 1, 0]);
});

test("a line is broken where nothing happened", () => {
  expect(drawLine([0, 5, null, 10], 10)).toBe("M12.5 100L37.5 50M87.5 0");
  expect(drawLine([null, null], 10)).toBe("");
});

test("a value without neighbours is found, so that it gets a dot", () => {
  expect(findLonely([1, null, 2, 3, null, 4])).toEqual([0, 5]);
  expect(findLonely([7])).toEqual([0]);
  expect(findLonely([null, 1, 2])).toEqual([]);
});
