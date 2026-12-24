# 0036. Find personal data with rules inside the gateway

- **Version:** 1
- **Status:** Accepted. Replaces one sentence of [0010](0010-pii-placeholders-v1.md): "Aadhaar candidates must pass the Verhoeff checksum"

## Context

[0010](0010-pii-placeholders-v1.md) says what happens to personal data: a placeholder goes to the provider, and the caller gets the value back. It does not say how the data is found, and its rule for Aadhaar was too narrow. We tried
twelve numbers that people would type in a test. Seven have a wrong check digit, among them 1234 5678 9012, and would have reached a provider.

## Decision

**Rules in the gateway's own memory.** No model, no other service.

- First every digit, dash and space is brought to its usual form, and invisible signs are left out. So ९८७६५ ४३२१० is found as well.
- Each way to write a number is one rule with an example beside it. Numbers that only happen to have ten digits, such as "add 75 82 59 12 53", stay.
- **Aadhaar:** twelve digits in groups of four are always hidden. Twelve digits in one row are hidden if the check digit is right or a word such as "Aadhaar", "UID" or "आधार" stands near.
- **Phone:** the usual ways to write a number are always hidden. Any other ten digits are hidden if a word such as "phone" or "फोन" stands near.
- A value that was found once is hidden everywhere in the request, also in tool calls and in fields that we do not know.

**The real values stay in memory for one request.** They are written nowhere.

## Alternatives considered

- **A small model for names and places, such as Presidio or GLiNER.** Finds names and addresses too. The brief does not ask for these, and a model takes a large part of the 50 ms that we may add to a request. It can be put behind
  the same function later.
- **A service of a cloud provider.** Little work for us. But the raw phone number would leave the company, which is what we want to prevent, and each request costs money.
- **Keep the values in Redis for a whole conversation.** Callers send the whole conversation with each request, so nothing is gained. It would be a store of personal data that somebody could steal.
- **Hide every twelve digits.** Order numbers would disappear, and a model cannot reason about what it does not see.

## Consequences

- Searching 10 KB of ordinary text takes about 0.2 ms.
- Names, addresses, numbers written as words, and text inside pictures or speech are not found.
- An order number that looks like a phone number is hidden from the model. The caller does not notice, because the answer has the real one.
- Twelve digits alone with a wrong check digit and no word near them go through. So do ten digits that begin with 1 to 5.
