"""Remove secrets and personal data from anything that is about to be written down.

It works in three ways, because each one misses something that another catches:

1. by field name: whatever is stored under "password" is hidden
2. by known value: the secrets this service was started with are hidden wherever they appear
3. by shape: text that looks like a key, a token or a phone number is hidden

These are pure functions: they take a value and return a clean copy.
"""

import re
from collections.abc import Iterable, Mapping

HIDDEN = "[hidden]"

# api_key, Authorization, SUPABASE_SECRET_KEY  ->  secret
# api_key_id, input_tokens, key_prefix         ->  not secret, because the word is not at the end
SECRET_NAME = re.compile(r"(key|token|secret|password|authorization|credentials?|cookie|ciphertext)$", re.IGNORECASE)

# postgresql://control_app:a-password@localhost  ->  "a-password"
PASSWORD_IN_ADDRESS = re.compile(r"(?<=://)(?P<user>[^\s:/@]*):(?P<password>[^\s/@]+)(?=@)")

# Replacing a very short value everywhere would destroy the log: the password "a" would hide every letter a.
SHORTEST_KNOWN_SECRET = 8

SHAPES = [
    # postgresql://control_app:a-password@localhost  ->  postgresql://control_app:[hidden]@localhost
    (PASSWORD_IN_ADDRESS, rf"\g<user>:{HIDDEN}"),
    # Authorization: Bearer abc.def-123  ->  Authorization: Bearer [hidden]
    (re.compile(r"\b(bearer|basic)\s+[\w.~+/=-]{8,}", re.IGNORECASE), rf"\1 {HIDDEN}"),
    # tmt_Zk3...  a key of our own
    (re.compile(r"\btmt_[\w-]+"), HIDDEN),
    # gsk_abc... (Groq), sk-or-v1-abc... (OpenRouter), sb_secret_abc... (Supabase)
    (re.compile(r"\b(gsk_|sk-|sb_secret_)[\w-]{8,}"), HIDDEN),
    # AIzaSyA... and AQ.Ab8...  (Google)
    (re.compile(r"\b(AIza|AQ\.)[\w-]{20,}"), HIDDEN),
    # 0123456789abcdef0123456789abcdef.AbCdEfGhIjKlMnOp  (Z.ai)
    (re.compile(r"\b[0-9a-f]{32}\.[A-Za-z0-9]{16}\b"), HIDDEN),
    # eyJhbGciOi.eyJzdWIiOi.c2lnbmF0dXJl  a signed login token
    (re.compile(r"\beyJ[\w-]+\.[\w-]+\.[\w-]+"), HIDDEN),
    # asha@example.com
    (re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+"), "[email]"),
    # 98765 43210, +91-9876543210, 09876543210
    (re.compile(r"(?<![\w-])(\+?91[ -]?|0)?[6-9]\d{4}[ -]?\d{5}(?![\w-])"), "[phone]"),
    # 2345 6789 0123, 234567890123  an Aadhaar number
    (re.compile(r"(?<![\w-])[2-9]\d{3}[ -]?\d{4}[ -]?\d{4}(?![\w-])"), "[aadhaar]"),
    # ABCDE1234F  a tax number (PAN)
    (re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b", re.IGNORECASE), "[pan]"),
]


def is_secret_name(name: str) -> bool:
    return SECRET_NAME.search(name) is not None


def find_secrets(environment: Mapping[str, str]) -> list[str]:
    """Collect the secret values a service was started with, including passwords inside addresses."""
    secrets = []
    for name, value in environment.items():
        if is_secret_name(name):
            secrets.append(value)
        for match in PASSWORD_IN_ADDRESS.finditer(value):
            secrets.append(match["password"])
    return secrets


class Redactor:
    """Cleans values. It knows the secrets of the running service."""

    def __init__(self, known_secrets: Iterable[str] = ()) -> None:
        long_enough = {secret for secret in known_secrets if len(secret) >= SHORTEST_KNOWN_SECRET}
        # Longest first, so that a secret containing a shorter one is not left half visible.
        self._known_secrets = sorted(long_enough, key=len, reverse=True)

    def clean(self, value: object) -> object:
        """Return a clean copy of any value, ready to become JSON."""
        if value is None or isinstance(value, bool | int | float):
            return value
        if isinstance(value, Mapping):
            return self._clean_mapping(value)
        if isinstance(value, list | tuple | set | frozenset):
            return [self.clean(item) for item in value]
        # Anything else, such as an exception, could hold a secret in its text.
        return self.clean_text(str(value))

    def clean_text(self, text: str) -> str:
        for secret in self._known_secrets:
            text = text.replace(secret, HIDDEN)
        for shape, replacement in SHAPES:
            text = shape.sub(replacement, text)
        return text

    def _clean_mapping(self, mapping: Mapping[object, object]) -> dict[str, object]:
        cleaned: dict[str, object] = {}
        for key, value in mapping.items():
            name = str(key)
            cleaned[self.clean_text(name)] = HIDDEN if is_secret_name(name) else self.clean(value)
        return cleaned
