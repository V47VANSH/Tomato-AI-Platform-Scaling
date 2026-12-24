"""A custom model: any server that speaks OpenAI's format (docs/decisions/0011-custom-models-and-mcp-v1.md)."""

from pydantic import BaseModel

# Callers send this when they do not care which model answers. A model with this name would get all their requests.
RESERVED_NAMES = frozenset({"auto"})


class CustomModel(BaseModel):
    """What one person prepares and another one approves. The key of the server is not in here."""

    name: str  # what callers send. Its provider has the same name
    base_url: str
    upstream_name: str  # what the server calls the model
    supports_tools: bool
    supports_json_schema: bool
    context_window: int
    input_micro_inr_per_mtok: int
    output_micro_inr_per_mtok: int
    price_source: str  # where the price comes from
