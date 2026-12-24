import { beforeEach, expect, test, vi } from "vitest";

import { change, look, readRefusal } from "@/control-plane/answers";

// Next.js leaves a page by throwing. So do these, with the place that somebody is sent to.
vi.mock("next/navigation", () => ({
  redirect: (address: string) => {
    throw new Error(`sent to ${address}`);
  },
  notFound: () => {
    throw new Error("not found");
  },
}));
const revalidatePath = vi.hoisted(() => vi.fn());
vi.mock("next/cache", () => ({ revalidatePath }));

beforeEach(() => revalidatePath.mockReset());

const accepted = <Data>(data: Data, status = 200) => ({ data, response: new Response(null, { status }) });
const refusal = (status: number, code: string, detail = "No, because.", field?: string) => ({
  error: { detail, code, field },
  response: new Response(null, { status }),
});

test("a page gets its answer", async () => {
  expect(await look(Promise.resolve(accepted({ name: "Refunds" })))).toEqual({ name: "Refunds" });
});

test.each([
  [401, "not_signed_in", "sent to /sign-in?why=ended"],
  [403, "password_change_needed", "sent to /new-password?why=temporary"],
  [403, "no_account", "sent to /no-account"],
])("%i %s: no page can be shown, and no change made", async (status, code, place) => {
  const answer = refusal(status, code);
  await expect(look(Promise.resolve(answer))).rejects.toThrow(place);
  await expect(change(Promise.resolve(answer))).rejects.toThrow(place);
});

test("a page about something that does not exist", async () => {
  await expect(look(Promise.resolve(refusal(404, "not_found")))).rejects.toThrow("not found");
});

test("a page that this role may not see says why", async () => {
  await expect(look(Promise.resolve(refusal(403, "not_allowed")))).rejects.toThrow("No, because.");
});

test("a change that was made: the pages behind the form are loaded again", async () => {
  expect(await change(Promise.resolve(accepted(undefined, 204)))).toEqual({ kind: "done", secret: undefined });
  expect(revalidatePath).toHaveBeenCalledWith("/", "layout");
});

test("a secret comes back once, and nothing else of the answer", async () => {
  const given = accepted({ id: "1", secret: "tk-1234" }, 201);
  expect(await change(Promise.resolve(given), (made) => made.secret)).toEqual({ kind: "done", secret: "tk-1234" });
});

test.each([404, 409, 422])("status %i: the form says what the platform said, and shows nothing new", async (status) => {
  const answer = refusal(status, "conflict", "This name is taken.", "name");
  const outcome = { kind: "refused", message: "This name is taken.", field: "name" };
  expect(await change(Promise.resolve(answer))).toEqual(outcome);
  expect(revalidatePath).not.toHaveBeenCalled();
});

test("nobody is told that a change failed when it may have been made", async () => {
  const outcome = await change(Promise.reject(new TypeError("fetch failed")));
  expect(outcome).toMatchObject({ kind: "refused", message: expect.stringContaining("please look") });
});

test.each([undefined, "Internal Server Error", null, { detail: ["no", "text"] }])(
  "an answer that is not a refusal of ours is not repeated to anybody: %j",
  (error) => {
    expect(readRefusal(error)).toEqual({ code: "unknown", detail: expect.stringContaining("inside the platform") });
  },
);
