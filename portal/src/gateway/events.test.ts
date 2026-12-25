import { expect, test } from "vitest";

import { readWords } from "@/gateway/events";

const say = (content: string) => `data: ${JSON.stringify({ choices: [{ delta: { content } }] })}\n\n`;
const DONE = "data: [DONE]\n\n";

/** The same bytes, cut into pieces of this size. */
function streamOf(text: string, size: number): ReadableStream<Uint8Array> {
  const bytes = new TextEncoder().encode(text);
  return new ReadableStream({
    start(controller) {
      for (let place = 0; place < bytes.length; place += size) controller.enqueue(bytes.slice(place, place + size));
      controller.close();
    },
  });
}

async function readAll(body: ReadableStream<Uint8Array>): Promise<string[]> {
  const words = [];
  for await (const word of readWords(body)) words.push(word);
  return words;
}

test.each([1, 2, 3, 7, 64, 10_000])("the network cuts the answer every %d bytes", async (size) => {
  const text = [
    `data: {"choices":[{"delta":{"role":"assistant"}}]}\n\n`,
    say("Refund "),
    say("of ₹250 "),
    say("नमस्ते\n\nधन्यवाद 🍅"), // empty lines inside an answer are written as \n in JSON
    `data: {"choices":[],"usage":{"prompt_tokens":3}}\n\n`,
    DONE,
  ].join("");
  expect(await readAll(streamOf(text, size))).toEqual(["Refund ", "of ₹250 ", "नमस्ते\n\nधन्यवाद 🍅"]);
});

test("what comes after the last event does not count", async () => {
  expect(await readAll(streamOf(say("a") + DONE + say("b"), 5))).toEqual(["a"]);
});

test("the gateway says why an answer broke off, and the words until then are not lost", async () => {
  const words: string[] = [];
  const failure = `data: {"error":{"message":"The provider broke off in the middle of the answer."}}\n\n`;
  const read = async () => {
    for await (const word of readWords(streamOf(say("Half an ") + failure, 9))) words.push(word);
  };
  await expect(read()).rejects.toThrow("The provider broke off in the middle of the answer.");
  expect(words).toEqual(["Half an "]);
});

test.each([say("Half"), say("Half") + "data: {", ""])(
  "an answer without a last event is not whole: %j",
  async (text) => {
    await expect(readAll(streamOf(text, 4))).rejects.toThrow("The answer broke off.");
  },
);

test("whoever stops listening hangs up", async () => {
  let isClosed = false;
  const endless = new ReadableStream<Uint8Array>({
    pull: (controller) => controller.enqueue(new TextEncoder().encode(say("again "))),
    cancel: () => {
      isClosed = true;
    },
  });
  for await (const word of readWords(endless)) {
    expect(word).toBe("again ");
    break;
  }
  expect(isClosed).toBe(true);
});
