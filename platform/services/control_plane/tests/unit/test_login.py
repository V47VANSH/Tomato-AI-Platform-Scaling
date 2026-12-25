"""Whom do we believe? With real signatures, a pretend login service and a pretend clock."""

import asyncio
import hmac
import json
import uuid
from dataclasses import FrozenInstanceError
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from control_plane.domain.people import SignedIn, make_temporary_password
from control_plane.domain.problems import NotSignedIn, Unavailable
from control_plane.services.login import Login
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

ISSUER = "https://login.example/auth/v1"
PERSON = uuid.uuid4()
SESSION = uuid.uuid4()
PRIVATE = ec.generate_private_key(ec.SECP256R1())


def public(private: ec.EllipticCurvePrivateKey | rsa.RSAPrivateKey, key_id: str, algorithm: str) -> jwt.PyJWK:
    maker = jwt.algorithms.ECAlgorithm if algorithm.startswith("ES") else jwt.algorithms.RSAAlgorithm
    described = json.loads(maker.to_jwk(private.public_key()))  # type: ignore[arg-type]
    return jwt.PyJWK({**described, "kid": key_id, "alg": algorithm})


class PretendService:
    """Hands out its keys, and counts how often it was asked."""

    def __init__(self, *keys: jwt.PyJWK) -> None:
        self.keys = {str(key.key_id): key for key in keys}
        self.is_away = False
        self.asked = 0

    async def read_keys(self) -> dict[str, jwt.PyJWK]:
        self.asked += 1
        await asyncio.sleep(0)  # others get their turn meanwhile, as with a real network
        if self.is_away:
            raise Unavailable("away")
        return self.keys


class Clock:
    now = 100.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def service() -> PretendService:
    return PretendService(public(PRIVATE, "first", "ES256"))


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def login(service: PretendService, clock: Clock) -> Login:
    return Login(service, ISSUER, clock)


def make_token(
    signed_by: object = PRIVATE,
    key_id: str | None = "first",
    algorithm: str = "ES256",
    changes: dict[str, object] | None = None,
) -> str:
    """A good token, with some claims changed. None removes one."""
    now = datetime.now(UTC)
    claims = {
        "sub": str(PERSON),
        "email": "Asha@Example.com",
        "iss": ISSUER,
        "aud": "authenticated",
        "iat": now,
        "exp": now + timedelta(hours=1),
        "session_id": str(SESSION),
        **(changes or {}),
    }
    headers = {} if key_id is None else {"kid": key_id}
    kept = {name: value for name, value in claims.items() if value is not None}
    return jwt.encode(kept, signed_by, algorithm=algorithm, headers=headers)  # type: ignore[arg-type]


def ask(login: Login, token: str, kind: str = "Bearer") -> SignedIn:
    return asyncio.run(login.identify(f"{kind} {token}"))


@pytest.mark.parametrize("kind", ["Bearer", "bearer", "BEARER"])
def test_a_good_token_says_who_it_is(login: Login, kind: str) -> None:
    person = ask(login, make_token(), kind)
    assert (person.id, person.email, person.session.id) == (PERSON, "asha@example.com", SESSION)
    assert person.session.token_ends_at - person.session.token_made_at == timedelta(hours=1)


def test_a_key_of_the_other_kind_works_too() -> None:
    """Which kind a project has is a choice in Supabase."""
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    login = Login(PretendService(public(private, "rsa", "RS256")), ISSUER)
    assert ask(login, make_token(private, "rsa", "RS256")).id == PERSON


NOW = datetime.now(UTC)


@pytest.mark.parametrize(
    "changes",
    [
        {"exp": NOW - timedelta(minutes=1)},
        {"exp": None},
        {"iat": NOW + timedelta(days=1)},  # made in the future. A day, because the whole run may take minutes
        {"iat": None},
        {"iss": "https://another.example/auth/v1"},
        {"iss": None},
        {"aud": "anon"},
        {"aud": None},
        {"sub": "not an id"},
        {"sub": None},
        {"email": None},
    ],
)
def test_a_token_with_one_wrong_claim_is_refused(login: Login, changes: dict[str, object]) -> None:
    with pytest.raises(NotSignedIn):
        ask(login, make_token(changes=changes))


def test_clocks_may_differ_a_little(login: Login) -> None:
    now = datetime.now(UTC)
    assert ask(login, make_token(changes={"exp": now - timedelta(seconds=5)})).id == PERSON
    assert ask(login, make_token(changes={"iat": now + timedelta(seconds=5)})).id == PERSON


def test_a_token_signed_by_somebody_else_is_refused(login: Login) -> None:
    with pytest.raises(NotSignedIn):
        ask(login, make_token(ec.generate_private_key(ec.SECP256R1())))


def test_a_changed_token_is_refused(login: Login) -> None:
    head, _, signature = make_token().split(".")
    _, changed, _ = make_token(changes={"sub": str(uuid.uuid4())}).split(".")
    with pytest.raises(NotSignedIn):
        ask(login, f"{head}.{changed}.{signature}")


def test_a_signature_with_the_public_key_as_a_shared_secret_is_refused(login: Login) -> None:
    """The oldest trick: everybody knows the public key, so nobody may sign with it as if it were a password."""
    known_to_all = PRIVATE.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)
    # Written by hand, because the library refuses to help with this.
    _, claims, _ = make_token().split(".")
    head = jwt.utils.base64url_encode(b'{"alg":"HS256","typ":"JWT","kid":"first"}').decode()
    signature = hmac.digest(known_to_all, f"{head}.{claims}".encode(), "sha256")
    with pytest.raises(NotSignedIn):
        ask(login, f"{head}.{claims}.{jwt.utils.base64url_encode(signature).decode()}")


def test_a_token_without_a_signature_is_refused(login: Login) -> None:
    with pytest.raises(NotSignedIn):
        ask(login, make_token(None, algorithm="none"))


def test_a_key_with_a_shared_secret_is_never_used() -> None:
    """Even if the login service itself offered one."""
    secret = b"s" * 32
    offered = jwt.PyJWK({"kty": "oct", "k": jwt.utils.base64url_encode(secret).decode(), "alg": "HS256", "kid": "bad"})
    with pytest.raises(NotSignedIn):
        ask(Login(PretendService(offered), ISSUER), make_token(secret, "bad", "HS256"))


@pytest.mark.parametrize("token", ["", "x", "a.b.c", "tmt_" + "A" * 43])
def test_nonsense_is_refused_without_asking_anybody(login: Login, service: PretendService, token: str) -> None:
    with pytest.raises(NotSignedIn):
        ask(login, token)
    assert service.asked == 0


def test_a_token_that_names_no_key_is_refused(login: Login, service: PretendService) -> None:
    with pytest.raises(NotSignedIn):
        ask(login, make_token(key_id=None))
    assert service.asked == 0


@pytest.mark.parametrize("authorization", ["", "Bearer", "Basic abc", "abc"])
def test_only_a_bearer_token_counts(login: Login, authorization: str) -> None:
    with pytest.raises(NotSignedIn):
        asyncio.run(login.identify(authorization))


@pytest.mark.parametrize("kind", ["Basic", "Token", ""])
def test_a_good_token_of_another_kind_does_not_count(login: Login, kind: str) -> None:
    with pytest.raises(NotSignedIn):
        asyncio.run(login.identify(f"{kind} {make_token()}"))


def test_who_signed_in_cannot_be_changed_afterwards(login: Login) -> None:
    person = ask(login, make_token())
    with pytest.raises(FrozenInstanceError):
        person.email = "somebody.else@tomato.example"  # type: ignore[misc]


# When the login service is asked for its keys


def test_the_keys_are_read_once_for_ten_minutes(login: Login, service: PretendService, clock: Clock) -> None:
    for seconds in (0, 1, 599):
        clock.now = 100 + seconds
        ask(login, make_token())
        assert service.asked == 1
    clock.now = 700
    ask(login, make_token())
    assert service.asked == 2


def test_many_at_the_start_ask_once(service: PretendService, clock: Clock) -> None:
    async def all_at_once() -> list[SignedIn]:
        login = Login(service, ISSUER, clock)
        return await asyncio.gather(*(login.identify(f"Bearer {make_token()}") for _ in range(20)))

    assert len(asyncio.run(all_at_once())) == 20
    assert service.asked == 1


def test_nobody_waits_while_the_keys_are_read_again(service: PretendService, clock: Clock) -> None:
    async def second_one_is_first() -> list[str]:
        login = Login(service, ISSUER, clock)
        await login.identify(f"Bearer {make_token()}")
        clock.now += 600
        done: list[str] = []

        async def come(name: str) -> None:
            await login.identify(f"Bearer {make_token()}")
            done.append(name)

        await asyncio.gather(come("reads them again"), come("goes on with the old ones"))
        return done

    assert asyncio.run(second_one_is_first()) == ["goes on with the old ones", "reads them again"]
    assert service.asked == 2


def test_a_new_key_is_found_and_a_withdrawn_one_is_forgotten(
    login: Login, service: PretendService, clock: Clock
) -> None:
    old = make_token()
    ask(login, old)
    private = ec.generate_private_key(ec.SECP256R1())
    service.keys = {"second": public(private, "second", "ES256")}

    clock.now += 10
    assert ask(login, make_token(private, "second")).id == PERSON
    with pytest.raises(NotSignedIn):
        ask(login, old)


def test_invented_keys_do_not_make_us_ask_every_time(login: Login, service: PretendService, clock: Clock) -> None:
    ask(login, make_token())
    for _ in range(50):
        with pytest.raises(NotSignedIn):
            ask(login, make_token(key_id="invented"))
    assert service.asked == 1
    for seconds, asked in ((9.9, 1), (0.1, 2)):
        clock.now += seconds
        with pytest.raises(NotSignedIn):
            ask(login, make_token(key_id="invented"))
        assert service.asked == asked


def test_who_is_signed_in_goes_on_while_the_login_service_is_away(
    login: Login, service: PretendService, clock: Clock, caplog: pytest.LogCaptureFixture
) -> None:
    ask(login, make_token())
    service.is_away = True
    clock.now += 3600
    assert ask(login, make_token()).id == PERSON
    assert service.asked == 2
    assert "cannot be read" in caplog.text
    # It is not asked again for every click.
    ask(login, make_token())
    assert service.asked == 2


def test_a_good_token_is_never_called_wrong_when_we_cannot_check_it(
    login: Login, service: PretendService, clock: Clock
) -> None:
    service.is_away = True
    for _ in range(2):  # also the second one, who does not ask again
        with pytest.raises(Unavailable):
            ask(login, make_token())
    service.is_away = False
    clock.now += 10
    assert ask(login, make_token()).id == PERSON


def test_without_a_login_service_nobody_is_let_in() -> None:
    with pytest.raises(Unavailable, match="SUPABASE_URL"):
        ask(Login(None, ISSUER), make_token())


# Temporary passwords


def test_temporary_passwords_fit_the_rules_of_a_login_service() -> None:
    passwords = {make_temporary_password() for _ in range(2000)}
    assert len(passwords) == 2000
    for password in passwords:
        assert len(password) == 19
        assert [len(group) for group in password.split("-")] == [4, 4, 4, 4]
        assert any(sign.islower() for sign in password)
        assert any(sign.isupper() for sign in password)
        assert any(sign.isdigit() for sign in password)
        assert not set(password) & set("lIoO01")
