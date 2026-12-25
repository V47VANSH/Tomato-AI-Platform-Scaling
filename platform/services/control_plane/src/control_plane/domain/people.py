"""People, as the login service and as we know them."""

import secrets
import string
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel

# Without letters that look alike, such as l, I, 1, O and 0: somebody will type this from a screen or a note.
LETTERS = "".join(sorted(set(string.ascii_letters) - set("lIoO")))
DIGITS = "23456789"


@dataclass(frozen=True)
class Session:
    """From signing in to signing out. It has a new token every hour, and each of them names it."""

    id: UUID
    token_made_at: datetime
    token_ends_at: datetime


@dataclass(frozen=True)
class SignedIn:
    """Who the login service says is asking. What they may do is never in its token."""

    id: UUID
    email: str
    session: Session


class TeamName(BaseModel):
    """A team in the list from which a person chooses."""

    id: UUID
    slug: str
    name: str
    is_platform: bool


class Me(BaseModel):
    """What the console shows about the person who uses it."""

    id: UUID
    email: str
    name: str
    must_change_password: bool
    teams: list[TeamName]


def make_temporary_password() -> str:
    """16 characters in four groups, such as Kx7m-Pq2v-9RtB-Wz4n: about 92 random bits.

    It always has a small letter, a capital letter, a digit and a sign, because a login service may ask for each.
    """
    while True:
        groups = ["".join(secrets.choice(LETTERS + DIGITS) for _ in range(4)) for _ in range(4)]
        password = "-".join(groups)
        has_all = (any(letter.islower() for letter in password), any(letter.isupper() for letter in password))
        if all(has_all) and any(sign.isdigit() for sign in password):
            return password
