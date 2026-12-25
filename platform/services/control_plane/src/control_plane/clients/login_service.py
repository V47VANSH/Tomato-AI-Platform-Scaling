"""Supabase Auth, or the pretend one in tests. It alone knows passwords (docs/decisions/0014-supabase-login-v3.md)."""

from uuid import UUID

import httpx2
import jwt

from control_plane.domain.problems import Invalid, Unavailable

LONGEST_WAIT_SECONDS = 5
AWAY = "The login service cannot be reached right now. Please try again in a minute."


class LoginService:
    def __init__(self, http: httpx2.AsyncClient, secret_key: str) -> None:
        """http: a client whose base address is that of the login service."""
        self._http = http
        # The whole service can be managed with this key. It goes nowhere else, and never to the console.
        self._as_admin = {"apikey": secret_key}

    async def read_keys(self) -> dict[str, jwt.PyJWK]:
        """The public keys that check its tokens, by their id."""
        answer = await self._ask("GET", "/auth/v1/.well-known/jwks.json", {})
        return {key.key_id: key for key in jwt.PyJWKSet.from_dict(answer.json()).keys if key.key_id}

    async def is_sign_up_closed(self) -> bool:
        answer = await self._ask("GET", "/auth/v1/settings", self._as_admin)
        return answer.json().get("disable_signup") is True

    async def add_account(self, email: str, password: str) -> UUID:
        """Create the account, or take over one that exists there with this address and give it this password.

        One can exist there and not here: made by hand in the dashboard, or left over because we crashed in between.
        """
        # Confirmed at once: nobody gets a mail, because an admin tells the person the password.
        account = {"email": email, "password": password, "email_confirm": True}
        answer = await self._ask("POST", "/auth/v1/admin/users", self._as_admin, account, allowed={422})
        if answer.status_code != 422:
            return UUID(answer.json()["id"])
        if answer.json().get("error_code") != "email_exists":
            raise Invalid(describe(answer))
        person = await self._find_account(email)
        await self.set_password(person, password)
        return person

    async def _find_account(self, email: str) -> UUID:
        answer = await self._ask("GET", "/auth/v1/admin/users", self._as_admin, params={"filter": email})
        for account in answer.json()["users"]:
            if account["email"].lower() == email:  # the filter also finds addresses that only contain this one
                return UUID(account["id"])
        raise Unavailable(AWAY)

    async def set_password(self, person: UUID, password: str) -> None:
        """Also ends all sessions of this person."""
        change = {"password": password, "email_confirm": True}
        await self._ask("PUT", f"/auth/v1/admin/users/{person}", self._as_admin, change)

    async def change_own_password(self, token: str, password: str) -> None:
        """In the person's own name, so that the login service applies its rules, such as "not the old one again"."""
        as_person = {**self._as_admin, "Authorization": f"Bearer {token}"}
        answer = await self._ask("PUT", "/auth/v1/user", as_person, {"password": password}, allowed={422})
        if answer.status_code == 422:
            raise Invalid(describe(answer))

    async def _ask(
        self,
        method: str,
        path: str,
        headers: dict[str, str],
        body: dict[str, object] | None = None,
        params: dict[str, str] | None = None,
        allowed: frozenset[int] | set[int] = frozenset(),
    ) -> httpx2.Response:
        """allowed: error statuses that the caller understands. Any other one means that the service does not work."""
        try:
            answer = await self._http.request(method, path, headers=headers, json=body, params=params)
        except httpx2.HTTPError as error:
            raise Unavailable(AWAY) from error
        if not answer.is_success and answer.status_code not in allowed:
            # Only the status: the answer could repeat an address.
            raise Unavailable(AWAY) from RuntimeError(f"{method} {path.rsplit('/', 1)[0]}: {answer.status_code}")
        return answer


def connect_login_service(address: str) -> httpx2.AsyncClient:
    return httpx2.AsyncClient(base_url=address, timeout=LONGEST_WAIT_SECONDS)


def describe(answer: httpx2.Response) -> str:
    """Its own words about a password that it does not accept. They are made for people."""
    return str(answer.json().get("msg", "The login service does not accept this password."))
