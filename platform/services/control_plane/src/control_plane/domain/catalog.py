"""The shape of a catalog file, and how its prices become rupees."""

import tomllib
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, model_validator

from control_plane.domain.provider_accounts import ModelKind

MICRO = 1_000_000  # we count money in millionths of a rupee, as whole numbers


class Part(BaseModel):
    model_config = ConfigDict(extra="forbid")  # a misspelled field is an error, not ignored


class Price(Part):
    """Dollars for one million tokens."""

    input_usd: Decimal
    output_usd: Decimal
    source: str


class Model(Part):
    name: str
    upstream_name: str
    kind: ModelKind = "chat"
    supports_tools: bool = False
    supports_json_schema: bool = False
    context_window: int
    is_slow: bool = False  # only a note for people
    price: Price


class Provider(Part):
    name: str
    vendor: str | None = None  # its entry in known.toml, so that the console knows its name and its other models
    base_url: str
    credential_env: str | None = None
    models: list[Model]


class Route(Part):
    name: str
    strategy: Literal["cheapest", "fastest", "best_quality", "weighted"]
    models: list[str]


class Catalog(Part):
    usd_inr_rate: Decimal
    is_test: bool = False
    providers: list[Provider]
    routes: list[Route]

    @model_validator(mode="after")
    def routes_name_known_models(self) -> Self:
        known = {model.name for provider in self.providers for model in provider.models}
        for route in self.routes:
            unknown = set(route.models) - known
            if unknown:
                raise ValueError(f"route {route.name} names unknown models: {sorted(unknown)}")
        return self

    def in_micro_inr(self, usd: Decimal) -> int:
        """0.33 dollars at 92.3659  ->  30480747, which is ₹30.480747"""
        return int((usd * self.usd_inr_rate * MICRO).to_integral_value(ROUND_HALF_UP))


def parse_catalog(text: str) -> Catalog:
    # As Decimal, because an ordinary 0.1 is not exactly 0.1, and this is money.
    return Catalog.model_validate(tomllib.loads(text, parse_float=Decimal))
