import { execFileSync } from "node:child_process";

import { expect, test } from "vitest";

import type { Question } from "@/gateway/ask";
import { writeCode } from "@/words/snippets";

const GATEWAY = "https://gateway.tomato.example";
const NASTY = `It's "late",\n$HOME \\n \`rm\` \${x} ₹250 'why?'`;
const QUESTION: Question = {
  model: "auto",
  messages: [
    { role: "system", content: "Be short." },
    { role: "user", content: NASTY },
  ],
  temperature: 0.2,
  max_tokens: 100,
};

/** Bash reads it, and says which words it would give to curl. */
test("curl gets exactly the question, whatever signs are in it", () => {
  const code = writeCode("curl", GATEWAY, QUESTION).replace(/^curl/, "printf '%s\\0'");
  const env = { ...process.env, TOMATO_API_KEY: "tmt_key" };
  const words = execFileSync("bash", ["-c", code], { encoding: "utf8", env }).split("\0");
  expect(words[0]).toBe(`${GATEWAY}/v1/chat/completions`);
  expect(words[2]).toBe("Authorization: Bearer tmt_key");
  expect(JSON.parse(words[6]!)).toEqual(QUESTION);
});

test("JavaScript sends exactly the question", async () => {
  const code = writeCode("JavaScript", GATEWAY, QUESTION);
  const program = `
    globalThis.fetch = async (address, { headers, body }) => {
      console.log(JSON.stringify({ address, headers, question: JSON.parse(body) }));
      return { json: async () => ({ choices: [{ message: { content: "Yes." } }] }) };
    };
    ${code}`;
  const env = { ...process.env, TOMATO_API_KEY: "tmt_key" };
  const said = execFileSync("node", ["--input-type=module", "-e", program], { encoding: "utf8", env }).split("\n");
  const sent = JSON.parse(said[0]!);
  expect([sent.address, sent.question]).toEqual([`${GATEWAY}/v1/chat/completions`, QUESTION]);
  expect(sent.headers.Authorization).toBe("Bearer tmt_key");
  expect(said[1]).toBe("Yes.");
});

test("Python, as people are used to it", () => {
  const question: Question = { model: "support-chat", messages: [{ role: "user", content: 'Say "hi"' }] };
  expect(writeCode("Python", GATEWAY, question)).toBe(`import os

from openai import OpenAI  # pip install openai

client = OpenAI(base_url="https://gateway.tomato.example/v1", api_key=os.environ["TOMATO_API_KEY"])
answer = client.chat.completions.create(
    model="support-chat",
    messages=[
        {"role": "user", "content": "Say \\"hi\\""},
    ],
)
print(answer.choices[0].message.content)`);
  expect(writeCode("Python", GATEWAY, QUESTION)).toContain("    temperature=0.2,\n    max_tokens=100,\n)");
});
