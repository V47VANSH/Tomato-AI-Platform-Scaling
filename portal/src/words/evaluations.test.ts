import { describe, expect, it } from "vitest";

import { accuracy, readCells, readQuestions, verdict } from "@/words/evaluations";

describe("a file with questions", () => {
  it("can be a table", () => {
    const file = '\uFEFFcustomer,message,expected\r\nAsha,"Late, and cold","Say ""sorry"""\r\nRavi,,Yes\r\n';
    expect(readQuestions(file)).toEqual([
      { variables: { customer: "Asha" }, message: "Late, and cold", expected: 'Say "sorry"', scorer: "exact" },
      { variables: { customer: "Ravi" }, message: "", expected: "Yes", scorer: "exact" },
    ]);
  });

  it("can have a JSON object in each line", () => {
    const file =
      '{"message": "Hi", "expected": {"refund": true}}\n\n{"variables": {"n": 5}, "expected": "5", "scorer": "judge"}';
    expect(readQuestions(file)).toEqual([
      { variables: {}, message: "Hi", expected: '{"refund":true}', scorer: "json_fields" },
      { variables: { n: "5" }, message: "", expected: "5", scorer: "judge" },
    ]);
  });

  it.each([
    ["", "no question"],
    ["name,answer\na,b", '"expected"'],
    ["message,expected\nonly one", "Row 1 has 1 cells"],
    ["message,expected\nHi,", "Question 1 has no expected answer"],
    ['message,expected\n"Hi,Yes', "a quote in the wrong place"],
    ['{"expected": "a"}\n{oops', "Line 2 is not a JSON object"],
    ['{"expected": "a", "scorer": "toString"}', '"scorer" is one of'],
  ])("says what is wrong with %j", (file, problem) => {
    expect(() => readQuestions(file)).toThrow(problem);
  });

  it("keeps new lines and empty cells", () => {
    expect(readCells('a,,"b\nc"\n,d,')).toEqual([
      ["a", "", "b\nc"],
      ["", "d", ""],
    ]);
  });
});

it("says how good answers are", () => {
  expect([accuracy(null), accuracy(0), accuracy(0.875), accuracy(1)]).toEqual(["–", "0%", "88%", "100%"]);
  expect([null, 0, 0.5, 1].map((score) => verdict(score).word)).toEqual(["no score", "wrong", "partly, 50%", "right"]);
});
