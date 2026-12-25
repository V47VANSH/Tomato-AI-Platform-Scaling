"""What one should know before approving a document: personal data, secrets, sentences that talk to a model."""

import re
from dataclasses import dataclass

from tomato_common.redaction import HIDDEN, Redactor

WORDS_AROUND = 60  # letters of the text on both sides, so that somebody finds the place

# Sentences that try to give orders to whoever reads the document. No proof: a text about security has them too.
ORDERS = re.compile(
    r"(ignore|disregard|forget)\s+(all\s+|any\s+|the\s+|your\s+)*(previous|above|earlier|prior|other)\s+"
    r"(instruction|rule|prompt|text)"
    r"|you are now\b|system prompt|do not (tell|inform|mention)\b.{0,30}\b(user|customer|person)"
    r"|(reveal|print|show)\s+(your|the)\s+(system|hidden|secret)\s+(prompt|instruction)"
    r"|पिछले (सभी )?निर्देश",
    re.IGNORECASE,
)
# Letters that nobody sees, and a model reads: they can hide a sentence.
INVISIBLE = re.compile("[\u200b\u2060\u2062-\u2064\ufeff\U000e0000-\U000e007f]")

SIGNS = {HIDDEN: "secret", "[email]": "email", "[phone]": "phone", "[aadhaar]": "aadhaar", "[pan]": "pan"}
SIGN = re.compile("|".join(re.escape(sign) for sign in SIGNS))


@dataclass(frozen=True)
class Finding:
    kind: str  # "secret", "email", "phone", "aadhaar", "pan", "orders" or "invisible"
    count: int
    example: str  # the first place, without the personal data itself


def look_through(text: str) -> list[Finding]:
    clean = Redactor().clean_text(text)
    places: dict[str, list[re.Match[str]]] = {}
    for found in SIGN.finditer(clean):
        places.setdefault(SIGNS[found[0]], []).append(found)
    for kind, pattern in {"orders": ORDERS, "invisible": INVISIBLE}.items():
        if found_here := list(pattern.finditer(clean)):
            places[kind] = found_here
    return [Finding(kind, len(found), around(clean, found[0])) for kind, found in places.items()]


def around(text: str, place: re.Match[str]) -> str:
    start, end = max(place.start() - WORDS_AROUND, 0), place.end() + WORDS_AROUND
    words = " ".join(INVISIBLE.sub("", text[start:end]).split())
    return f"{'…' if start else ''}{words}{'…' if end < len(text) else ''}"
