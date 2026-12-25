"""The addresses of Supabase Auth that the console and the control plane use, with the same answers."""

import time
from typing import Annotated
from uuid import UUID

from fastapi import Body, Depends, FastAPI, Header, Request
from fastapi.responses import JSONResponse

from mock_login.accounts import Account, Accounts, Refusal, Session
from mock_login.settings import Settings
from mock_login.tokens import Tokens


def create_mock_login(settings: Settings) -> FastAPI:
    app = FastAPI(title="Pretend login service", openapi_url=None)
    accounts = app.state.accounts = Accounts()  # "state": tests take a short cut and use them directly
    tokens = app.state.tokens = Tokens(f"{settings.address}/auth/v1", settings.token_lifetime)
    if settings.first_email:
        accounts.add(settings.first_email, settings.first_password.get_secret_value())
    app.add_exception_handler(Refusal, answer_refusal)

    def check_key(apikey: Annotated[str, Header()] = "") -> None:
        """Either of the two keys of a project."""
        if apikey not in (settings.publishable_key, settings.secret_key.get_secret_value()):
            raise Refusal(401, "no_api_key", "No API key found in request")

    def check_secret_key(apikey: Annotated[str, Header()] = "") -> None:
        if apikey != settings.secret_key.get_secret_value():
            raise Refusal(403, "not_admin", "User not allowed")

    def read_session(authorization: Annotated[str, Header()] = "") -> Session:
        return tokens.read(authorization.removeprefix("Bearer "))

    def describe_session(account: Account, session: Session, renews: str) -> dict[str, object]:
        seconds = int(tokens.lifetime.total_seconds())
        return {
            "access_token": tokens.make(account, session),
            "token_type": "bearer",
            "expires_in": seconds,
            "expires_at": int(time.time()) + seconds,
            "refresh_token": renews,
            "user": describe(account),
        }

    with_key = [Depends(check_key)]
    as_admin = [Depends(check_secret_key)]

    @app.get("/health")
    async def say_healthy() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/auth/v1/.well-known/jwks.json")
    async def give_keys() -> dict[str, object]:
        return {"keys": [tokens.describe_public_key()]}

    @app.get("/auth/v1/settings", dependencies=with_key)
    async def give_settings() -> dict[str, object]:
        return {"external": {"email": True}, "disable_signup": not settings.sign_up_open, "mailer_autoconfirm": False}

    @app.post("/auth/v1/token", dependencies=with_key)
    async def sign_in(grant_type: str, body: Annotated[dict[str, object], Body()]) -> dict[str, object]:
        if grant_type == "refresh_token":
            return describe_session(*accounts.renew(str(body.get("refresh_token"))))
        return describe_session(*accounts.sign_in(str(body.get("email")), str(body.get("password"))))

    @app.get("/auth/v1/user", dependencies=with_key)
    async def give_user(session: Annotated[Session, Depends(read_session)]) -> dict[str, object]:
        return describe(accounts.get(session.person))

    @app.put("/auth/v1/user", dependencies=with_key)
    async def change_password(
        session: Annotated[Session, Depends(read_session)], password: Annotated[str, Body(embed=True)]
    ) -> dict[str, object]:
        return describe(accounts.change_own_password(session.person, password, session.id))

    @app.post("/auth/v1/logout", dependencies=with_key, status_code=204)
    async def sign_out(session: Annotated[Session, Depends(read_session)], scope: str = "global") -> None:
        """scope "local" is what our console asks for: this session and no other."""
        if scope == "local":
            accounts.end_session(session.id)
        else:
            accounts.end_sessions(session.person)

    @app.get("/auth/v1/admin/users", dependencies=as_admin)
    async def find_accounts(filter: str = "") -> dict[str, object]:  # noqa: A002  the name that Supabase uses
        return {"users": [describe(account) for account in accounts.find(filter)], "aud": "authenticated"}

    @app.post("/auth/v1/admin/users", dependencies=as_admin)
    async def add_account(
        email: Annotated[str, Body(embed=True)], password: Annotated[str, Body(embed=True)]
    ) -> dict[str, object]:
        return describe(accounts.add(email, password))

    @app.put("/auth/v1/admin/users/{person}", dependencies=as_admin)
    async def set_password(person: UUID, password: Annotated[str, Body(embed=True)]) -> dict[str, object]:
        return describe(accounts.set_password(person, password))

    @app.delete("/auth/v1/admin/users/{person}", dependencies=as_admin)
    async def remove_account(person: UUID) -> dict[str, object]:
        accounts.remove(person)
        return {}

    return app


async def answer_refusal(_: Request, refusal: Exception) -> JSONResponse:
    assert isinstance(refusal, Refusal)  # noqa: S101  registered for nothing else
    body = {"code": refusal.status, "error_code": refusal.code, "msg": refusal.message}
    return JSONResponse(body, status_code=refusal.status)


def describe(account: Account) -> dict[str, object]:
    return {
        "id": str(account.id),
        "aud": "authenticated",
        "role": "authenticated",
        "email": account.email,
        "email_confirmed_at": account.created_at,
        "phone": "",
        "app_metadata": {"provider": "email", "providers": ["email"]},
        "user_metadata": {"email_verified": True},
        "created_at": account.created_at,
        "updated_at": account.created_at,
        "is_anonymous": False,
    }
