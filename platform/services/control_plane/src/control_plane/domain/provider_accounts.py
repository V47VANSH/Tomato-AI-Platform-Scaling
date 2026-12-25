"""A provider account: an address, a key, and the models behind it (docs/decisions/0042-provider-accounts-v2.md)."""

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel

# How an account wants to be asked. "web_service": it is no model, and gets each call as it came.
Format = Literal["openai_format", "anthropic", "web_service"]
# What a model answers. Each has its own address. "service": one call of a web service.
ModelKind = Literal["chat", "embedding", "rerank", "moderation", "service"]
DataLevel = Literal["public", "internal", "confidential", "restricted"]  # how sensitive data is, the least first


class NewPrice(BaseModel):
    """In micro-rupees for a million tokens: ₹1 is 1,000,000."""

    input_micro_inr_per_mtok: int
    output_micro_inr_per_mtok: int
    # What the provider still remembers of an earlier question. None: it costs the same as the rest of the input.
    cache_read_micro_inr_per_mtok: int | None = None
    cache_write_micro_inr_per_mtok: int | None = None
    call_micro_inr: int = 0  # for one call of a web service. Models have none
    usd_inr_rate: Decimal | None = None  # with which a price in dollars became rupees
    price_source: str  # where the price comes from


class NewModel(NewPrice):
    """What one person types in, or takes from the list of known models, and another one approves."""

    name: str  # callers send "account/name"
    kind: ModelKind
    upstream_name: str  # what the provider calls it. For a web service the call: "POST /search"
    supports_tools: bool
    supports_json_schema: bool
    context_window: int


class NewAccount(BaseModel):
    """The same for the account. What it holds of keys is not in here, so it can be shown and written down."""

    vendor: str | None  # an entry of catalog/known.toml. None: a server that we do not know
    format: Format
    base_url: str
    data_level: DataLevel  # the most sensitive data that may be sent there
    header_names: list[str]  # sent besides the key


def name_in_company(team_slug: str, name: str, *, is_platform: bool) -> str:
    """Names of accounts are for the whole company, because callers write "account/model"."""
    return name if is_platform or name.startswith(f"{team_slug}-") else f"{team_slug}-{name}"
