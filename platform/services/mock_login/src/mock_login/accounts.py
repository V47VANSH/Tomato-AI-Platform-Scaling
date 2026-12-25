"""The accounts and sessions of the pretend login service, in memory. After a restart only the first account is left."""

import hashlib
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

SHORTEST_PASSWORD = 8


class Refusal(Exception):
    """What Supabase answers in the same case: a status, a word for programs and a sentence for people."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


@dataclass
class Account:
    email: str
    password_hash: str
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    @property
    def id(self) -> UUID:
        """The same after every restart, because our database remembers people by it."""
        return uuid5(NAMESPACE_URL, f"mailto:{self.email}")


@dataclass(frozen=True)
class Session:
    """One signing in. It keeps its id when it is renewed."""

    person: UUID
    id: UUID = field(default_factory=uuid4)


class Accounts:
    def __init__(self) -> None:
        self._by_id: dict[UUID, Account] = {}
        self._sessions: dict[str, Session] = {}  # by the token that renews them

    def add(self, email: str, password: str) -> Account:
        account = Account(email.lower(), hash_password(password))
        if account.id in self._by_id:
            raise Refusal(422, "email_exists", "A user with this email address has already been registered")
        check_strength(password)
        self._by_id[account.id] = account
        return account

    def get(self, person: UUID) -> Account:
        if person not in self._by_id:
            raise Refusal(404, "user_not_found", "User not found")
        return self._by_id[person]

    def find(self, part_of_the_address: str) -> list[Account]:
        return [account for account in self._by_id.values() if part_of_the_address in account.email]

    def remove(self, person: UUID) -> None:
        self.get(person)
        self.end_sessions(person)
        del self._by_id[person]

    def set_password(self, person: UUID, password: str, *, keep: UUID | None = None) -> Account:
        """Ends all sessions of this person, except the one to keep."""
        account = self.get(person)
        check_strength(password)
        account.password_hash = hash_password(password)
        self.end_sessions(person, keep)
        return account

    def change_own_password(self, person: UUID, password: str, session: UUID) -> Account:
        """session: the one in which it was chosen. It goes on."""
        if self.get(person).password_hash == hash_password(password):
            raise Refusal(422, "same_password", "New password should be different from the old password.")
        return self.set_password(person, password, keep=session)

    def sign_in(self, email: str, password: str) -> tuple[Account, Session, str]:
        """Return the account, its new session, and a token that renews the session."""
        for account in self._by_id.values():
            if account.email == email.lower() and account.password_hash == hash_password(password):
                session = Session(account.id)
                return account, session, self._make_renewing_token(session)
        raise Refusal(400, "invalid_credentials", "Invalid login credentials")

    def renew(self, token: str) -> tuple[Account, Session, str]:
        """Each of these tokens works once."""
        session = self._sessions.pop(token, None)
        if session is None:
            raise Refusal(400, "refresh_token_not_found", "Invalid Refresh Token: Refresh Token Not Found")
        return self.get(session.person), session, self._make_renewing_token(session)

    def end_session(self, session: UUID) -> None:
        self._sessions = {token: one for token, one in self._sessions.items() if one.id != session}

    def end_sessions(self, person: UUID, keep: UUID | None = None) -> None:
        """All of this person, except the one to keep."""
        self._sessions = {token: one for token, one in self._sessions.items() if one.person != person or one.id == keep}

    def _make_renewing_token(self, session: Session) -> str:
        token = secrets.token_urlsafe(12)
        self._sessions[token] = session
        return token


def hash_password(password: str) -> str:
    """Quick to break and good enough here: these accounts are invented, and gone after a restart."""
    return hashlib.sha256(password.encode()).hexdigest()


def check_strength(password: str) -> None:
    if len(password) < SHORTEST_PASSWORD:
        raise Refusal(422, "weak_password", f"Password should be at least {SHORTEST_PASSWORD} characters.")
