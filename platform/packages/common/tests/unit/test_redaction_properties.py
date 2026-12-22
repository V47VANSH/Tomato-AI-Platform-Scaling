"""Rules that must hold for every value, not only for the examples we thought of.

Hypothesis invents hundreds of values for each test. When one breaks the rule, it looks for the smallest that does.
"""

import json
import string

from hypothesis import given
from hypothesis import strategies as any_value
from tomato_common.redaction import HIDDEN, Redactor

LETTERS_AND_DIGITS = string.ascii_letters + string.digits
secrets = any_value.text(LETTERS_AND_DIGITS, min_size=8, max_size=40)
whatever_json_allows = any_value.recursive(
    any_value.none() | any_value.booleans() | any_value.integers() | any_value.text(),
    lambda inner: any_value.lists(inner) | any_value.dictionaries(any_value.text(), inner),
    max_leaves=15,
)


@given(known=any_value.lists(secrets, min_size=1, max_size=4), before=any_value.text(), after=any_value.text())
def test_a_known_secret_never_gets_through(known: list[str], before: str, after: str) -> None:
    cleaned = Redactor(known).clean_text(before + known[0] + after)

    assert known[0] not in cleaned


@given(
    random_part=any_value.text(LETTERS_AND_DIGITS + "_-", min_size=1),
    around=any_value.sampled_from([" ", "\n", '"', ",", "/"]),
)
def test_no_key_of_ours_gets_through(random_part: str, around: str) -> None:
    cleaned = Redactor().clean_text(f"key{around}tmt_{random_part}{around}end")

    assert cleaned == f"key{around}{HIDDEN}{around}end"


@given(value=whatever_json_allows)
def test_every_value_can_be_written_as_json(value: object) -> None:
    json.dumps(Redactor().clean(value))


@given(text=any_value.text())
def test_cleaning_twice_changes_nothing_more(text: str) -> None:
    once = Redactor().clean_text(text)

    assert Redactor().clean_text(once) == once
