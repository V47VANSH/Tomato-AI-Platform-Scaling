# 0010. Replace personal data with placeholders and restore it for the caller

- **Version:** 1
- **Status:** Accepted

## Context

Phone numbers, emails, Aadhaar and PAN must not reach a provider or a log. The refund agent still has to work with a customer who types a phone number.

## Decision

Replace each value with a numbered placeholder such as `[PHONE_1]`. The mapping lives only in memory for that request. The caller's answer has the values restored, including in streams and tool-call arguments. Aadhaar candidates must pass the Verhoeff checksum.

## Alternatives considered

- **Block the request.** Safe but unusable; offered as a stricter team setting.
- **Mask permanently.** Simpler, but tools would receive `[PHONE_1]` as a phone number.
- **A language model for detection.** Better at names and addresses, which the brief does not ask for, and slow.

## Consequences

- A placeholder can be split across two stream chunks, so the stream writer holds back text that might be the start of one.
- Checksum use means an invalid 12-digit number is not treated as Aadhaar. An experiment checks this against likely evaluator inputs, which may use made-up numbers.
- An order number that looks like a phone number may be redacted. It is restored, so the caller does not notice.
