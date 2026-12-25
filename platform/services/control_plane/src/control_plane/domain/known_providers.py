"""The providers and models that the console offers, so that nobody has to look up an address or a price."""

import tomllib
from decimal import ROUND_HALF_UP, Decimal

from pydantic import BaseModel, ConfigDict

from control_plane.domain.catalog import MICRO
from control_plane.domain.provider_accounts import Format, ModelKind, NewModel


class Part(BaseModel):
    model_config = ConfigDict(extra="forbid")  # a misspelled field is an error, not ignored


class KnownModel(Part):
    """Prices are in dollars for one million tokens."""

    name: str
    upstream_name: str = ""  # empty: the same as the name
    kind: ModelKind = "chat"
    tools: bool = False
    json_schema: bool = False
    context_window: int
    input_usd: Decimal
    output_usd: Decimal = Decimal(0)
    cache_read_usd: Decimal | None = None  # what it remembers of an earlier question. None: the same as input_usd
    cache_write_usd: Decimal | None = None


class Vendor(Part):
    id: str
    name: str
    format: Format
    base_url: str  # with capital letters where somebody has to fill something in
    key_page: str  # where one gets a key
    price_page: str
    models: list[KnownModel] = []


class KnownProviders(Part):
    usd_inr_rate: Decimal  # rupees for one dollar, the rate of catalog/real.toml
    price_source: str
    vendors: list[Vendor]

    def find(self, vendor_id: str) -> Vendor | None:
        return next((vendor for vendor in self.vendors if vendor.id == vendor_id), None)

    def in_micro_inr(self, usd: Decimal) -> int:
        return int((usd * self.usd_inr_rate * MICRO).to_integral_value(ROUND_HALF_UP))

    def in_micro_inr_or_none(self, usd: Decimal | None) -> int | None:
        return None if usd is None else self.in_micro_inr(usd)

    def describe(self, model: KnownModel) -> NewModel:
        """In the form in which every model is stored, with its price in rupees."""
        return NewModel(
            name=model.name,
            kind=model.kind,
            upstream_name=model.upstream_name or model.name,
            supports_tools=model.tools,
            supports_json_schema=model.json_schema,
            context_window=model.context_window,
            input_micro_inr_per_mtok=self.in_micro_inr(model.input_usd),
            output_micro_inr_per_mtok=self.in_micro_inr(model.output_usd),
            cache_read_micro_inr_per_mtok=self.in_micro_inr_or_none(model.cache_read_usd),
            cache_write_micro_inr_per_mtok=self.in_micro_inr_or_none(model.cache_write_usd),
            usd_inr_rate=self.usd_inr_rate,
            price_source=self.price_source,
        )


def parse_known_providers(text: str, usd_inr_rate: Decimal) -> KnownProviders:
    return KnownProviders(usd_inr_rate=usd_inr_rate, **tomllib.loads(text, parse_float=Decimal))
