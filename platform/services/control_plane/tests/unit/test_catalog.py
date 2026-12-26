"""The two catalog files, and the arithmetic with money."""

from decimal import Decimal

import pytest
from control_plane.domain.catalog import Catalog, parse_catalog
from control_plane.services.catalog import read_known_providers, read_real_catalog, read_test_catalog
from pydantic import ValidationError

SMALL = """
usd_inr_rate = 92.3659
[[providers]]
name = "p"
base_url = "https://p.example"
[[providers.models]]
name = "m"
upstream_name = "m"
supports_tools = true
supports_json_schema = true
context_window = 1000
price = { input_usd = 0.33, output_usd = 0.71, source = "https://p.example/prices" }
[[routes]]
name = "default"
strategy = "cheapest"
models = ["m"]
"""


def test_dollars_become_whole_micro_rupees() -> None:
    catalog = parse_catalog(SMALL)

    # 0.33 x 92.3659 = 30.480747
    assert catalog.in_micro_inr(Decimal("0.33")) == 30_480_747
    assert catalog.in_micro_inr(Decimal(0)) == 0


@pytest.mark.parametrize(("rate", "expected"), [("0.0000014", 1), ("0.0000015", 2), ("0.0000025", 3)])
def test_half_a_micro_rupee_is_rounded_up(rate: str, expected: int) -> None:
    catalog = Catalog(usd_inr_rate=Decimal(rate), providers=[], routes=[])

    assert catalog.in_micro_inr(Decimal(1)) == expected


def test_a_price_is_read_exactly() -> None:
    """As an ordinary number, 0.33 would be 0.330000000000000015..."""
    [provider] = parse_catalog(SMALL).providers

    assert str(provider.models[0].price.input_usd) == "0.33"


def test_a_model_can_only_do_what_the_file_says() -> None:
    [provider] = parse_catalog(
        SMALL.replace("supports_tools = true\n", "").replace("supports_json_schema = true\n", "")
    ).providers

    assert not provider.models[0].supports_tools
    assert not provider.models[0].supports_json_schema


def test_a_route_with_an_unknown_model_is_refused() -> None:
    with pytest.raises(ValidationError, match=r"route default names unknown models: \['x', 'y'\]"):
        parse_catalog(SMALL.replace('models = ["m"]', 'models = ["y", "m", "x"]'))


def test_a_misspelled_field_is_refused() -> None:
    with pytest.raises(ValidationError, match="suports_tools"):
        parse_catalog(SMALL.replace("supports_tools", "suports_tools"))


def test_the_real_catalog_has_a_default_route_over_several_providers() -> None:
    catalog = read_real_catalog()

    [default] = [route for route in catalog.routes if route.name == "default"]
    behind = {p.name for p in catalog.providers for model in p.models if model.name in default.models}
    assert len(behind) >= 2  # otherwise one provider's outage could stop everything
    assert not catalog.is_test
    assert all(provider.credential_env for provider in catalog.providers)


def test_every_real_price_says_where_it_comes_from() -> None:
    for provider in read_real_catalog().providers:
        for model in provider.models:
            assert model.price.source.startswith("https://"), model.name
            assert 0 < model.price.input_usd <= model.price.output_usd, model.name


def test_the_test_catalog_uses_the_given_address() -> None:
    catalog = read_test_catalog("http://127.0.0.1:8900/v1")

    assert catalog.is_test
    assert {provider.base_url for provider in catalog.providers} == {"http://127.0.0.1:8900/v1"}
    assert [route.name for route in catalog.routes] == ["test", "test-vectors"]


def test_the_console_knows_every_real_provider() -> None:
    """Otherwise it would call Groq "a server of our own", and could not offer its other models."""
    known = read_known_providers()
    for provider in read_real_catalog().providers:
        vendor = known.find(provider.vendor or "")
        assert vendor is not None, provider.name
        assert (vendor.id, vendor.base_url) == (provider.name, provider.base_url)


def test_no_shared_route_has_a_slow_model() -> None:
    catalog = read_real_catalog()
    slow = {model.name for provider in catalog.providers for model in provider.models if model.is_slow}
    assert slow == {"nemotron-3.5-lightning"}
    assert not slow & {model for route in catalog.routes for model in route.models}
