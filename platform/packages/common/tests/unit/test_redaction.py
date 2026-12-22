import pytest
from tomato_common.redaction import HIDDEN, Redactor, find_secrets, is_secret_name

# Every value here is invented.


@pytest.mark.parametrize(
    "secret",
    [
        "tmt_Zk3vN8qLw2XyRb5TnPc7",
        "gsk_inventedInvented1234",
        "sk-or-v1-0123456789abcdef",
        "sb_secret_invented_12345",
        "AIza" + "SyInventedInvented1234567",
        "AQ." + "Ab8Invented_Invented-1234",
        "0123456789abcdef0123456789abcdef.AbCdEfGhIjKlMnOp",
        "eyJhbGciOiJFUzI1NiJ9.eyJzdWIiOiIxIn0.c2lnbmF0dXJl",
    ],
)
def test_text_shaped_like_a_key_is_hidden(secret: str) -> None:
    cleaned = Redactor().clean_text(f"the provider refused {secret}, trying the next one")

    assert cleaned == f"the provider refused {HIDDEN}, trying the next one"


def test_the_key_in_a_header_is_hidden() -> None:
    assert Redactor().clean_text("Authorization: Bearer abc.def-123") == f"Authorization: Bearer {HIDDEN}"


def test_the_password_in_an_address_is_hidden() -> None:
    cleaned = Redactor().clean_text("no answer from postgresql://control_app:pass-word@localhost:5433/tomato")

    assert cleaned == f"no answer from postgresql://control_app:{HIDDEN}@localhost:5433/tomato"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("call 98765 43210 now", "call [phone] now"),
        ("call +91-9876543210 now", "call [phone] now"),
        ("mail asha@example.com now", "mail [email] now"),
        ("Aadhaar 2345 6789 0123 given", "Aadhaar [aadhaar] given"),
        ("PAN abcde1234f given", "PAN [pan] given"),
        # The edges of each rule.
        ("6000000000", "[phone]"),
        ("919876543210", "[phone]"),  # 12 digits, but with the country code
        ("91 98765 43210", "[phone]"),
        ("09876543210", "[phone]"),
        ("200000000000", "[aadhaar]"),
        ("2345-6789-0123", "[aadhaar]"),
        ("a.b+c@mail.example.co.in", "[email]"),
        ("98765 43210, 98765 43211", "[phone], [phone]"),
    ],
)
def test_personal_data_is_hidden(text: str, expected: str) -> None:
    assert Redactor().clean_text(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "order 1042 costs 740 rupees",
        "request 0198f3a2-7c41-7d3e-9b1a-234567890123",  # an id whose last part looks like an Aadhaar number
        "trace 4bf92f3577b34da6a3ce929d0e0e4736",
        "created at 1797955590",
        "5999999999",  # Indian mobile numbers begin with 6 to 9
        "987654321",  # one digit short
        "98765432101",  # one digit long
        "199999999999",  # no Aadhaar number begins with 0 or 1
        "ABCDE12345",  # a PAN ends with a letter
        "asha@localhost",
        "GET /teams/{team_id} took 12.5 ms",
    ],
)
def test_ordinary_text_is_left_alone(text: str) -> None:
    assert Redactor().clean_text(text) == text


@pytest.mark.parametrize(
    "name", ["password", "api_key", "Authorization", "SUPABASE_SECRET_KEY", "credential_ciphertext"]
)
def test_names_of_secrets(name: str) -> None:
    assert is_secret_name(name)


@pytest.mark.parametrize("name", ["api_key_id", "input_tokens", "key_prefix", "monkey_business", "status"])
def test_names_that_only_sound_like_secrets(name: str) -> None:
    assert not is_secret_name(name)


def test_nested_values_are_cleaned() -> None:
    value = {
        "team": {"name": "Support", "api_key": "anything at all"},
        "attempts": [{"error": ValueError("gsk_inventedInvented1234 was refused")}],
        "input_tokens": 12,
        "is_stream": True,
        "route": None,
    }

    assert Redactor().clean(value) == {
        "team": {"name": "Support", "api_key": HIDDEN},
        "attempts": [{"error": f"{HIDDEN} was refused"}],
        "input_tokens": 12,
        "is_stream": True,
        "route": None,
    }


def test_known_secrets_are_hidden_whatever_they_look_like() -> None:
    redactor = Redactor(["plain-looking-words", "plain-looking-words-and-more"])

    assert redactor.clean_text("got plain-looking-words-and-more") == f"got {HIDDEN}"


def test_values_that_are_not_text_are_cleaned_as_text() -> None:
    assert Redactor().clean(("tmt_abc", 1.5, {"tmt_abc"})) == [HIDDEN, 1.5, [HIDDEN]]
    assert Redactor().clean({"tmt_abc": 1}) == {HIDDEN: 1}  # also the name of a field


@pytest.mark.parametrize(("length", "is_hidden"), [(7, False), (8, True)])
def test_the_shortest_known_secret(length: int, is_hidden: bool) -> None:
    secret = "q" * length

    assert (Redactor([secret]).clean_text(f"got {secret}") == f"got {HIDDEN}") == is_hidden


def test_very_short_secrets_do_not_destroy_the_log() -> None:
    assert Redactor(["a"]).clean_text("a team was created") == "a team was created"


def test_secrets_are_found_in_the_environment() -> None:
    environment = {
        "TOMATO_GATEWAY_TOKEN": "token-value",
        "CONTROL_PLANE_DATABASE_URL": "postgresql://control_app:address-password@localhost/tomato",
        "CONTROL_PLANE_PORT": "8000",
    }

    assert sorted(find_secrets(environment)) == ["address-password", "token-value"]
