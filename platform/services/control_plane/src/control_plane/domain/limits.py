"""Limits, in the words that the database and the gateway use too (docs/decisions/0052-limits-and-alerts-v1.md)."""

from typing import Literal

Counted = Literal["together", "team", "person", "application", "model"]  # each one has the whole limit for itself
LimitPeriod = Literal["minute", "hour", "day", "week", "month", "quarter", "total"]
Measure = Literal["money", "tokens", "requests"]
ChannelKind = Literal["slack", "webhook"]
