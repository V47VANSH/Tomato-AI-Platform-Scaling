/**
 * Reading an answer that comes word by word: lines "data: {…}" with an empty line after each, and "data: [DONE]" at the
 * end ("server-sent events"). The network cuts it anywhere, also in the middle of a letter.
 */

/** Gives the words as they come. Throws an error with the reason if the answer breaks off. */
export async function* readWords(body: ReadableStream<Uint8Array>): AsyncGenerator<string> {
  for await (const event of readEvents(body)) {
    if (event === "[DONE]") return;
    const { choices, error } = JSON.parse(event);
    if (error) throw new Error(error.message);
    const words = choices?.[0]?.delta?.content; // some events only say who speaks, or how many tokens it was
    if (words) yield words;
  }
  throw new Error("The answer broke off."); // the gateway always sends a last event
}

async function* readEvents(body: ReadableStream<Uint8Array>): AsyncGenerator<string> {
  const reader = body.getReader();
  const decoder = new TextDecoder(); // keeps the beginning of a cut letter until the rest arrives
  let waiting = "";
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) return;
      waiting += decoder.decode(value, { stream: true });
      const parts = waiting.split("\n\n");
      waiting = parts.pop()!; // not whole yet
      for (const part of parts) {
        if (part.startsWith("data: ")) yield part.slice("data: ".length);
      }
    }
  } finally {
    await reader.cancel().catch(() => {}); // whoever stops listening hangs up
  }
}
