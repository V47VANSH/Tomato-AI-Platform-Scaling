"""How a key of ours is made. The gateway checks the same form in gateway/internal/auth/key.go."""

import hashlib
import secrets
from dataclasses import dataclass, field

START = "tmt_"  # lets people, our logs and secret scanners recognise a key

# How often a person may ask, with a key of their own or in the playground. It is for trying things out. An application
# gets a key with the limit it needs.
PER_MINUTE_OF_A_PERSON = 60

# A key for an assistant that reads the numbers of the platform (docs/decisions/0025). The database refuses longer ones.
LONGEST_REPORT_KEY = 30  # days
PER_MINUTE_OF_REPORTS = 30


@dataclass
class NewKey:
    secret: str = field(repr=False)  # shown to its owner once, and never stored. repr=False keeps it out of logs
    prefix: str  # tmt_Zk3v, enough to recognise a key in a list
    hash: str  # what we store. The gateway hashes what it receives and compares


def make_key() -> NewKey:
    secret = START + secrets.token_urlsafe(32)  # 32 random bytes, as 43 characters
    return NewKey(secret, secret[: len(START) + 4], hash_key(secret))


def hash_key(secret: str) -> str:
    """A plain SHA-256. Slow password hashes protect words that people invent; nobody can guess 32 random bytes."""
    return hashlib.sha256(secret.encode()).hexdigest()
