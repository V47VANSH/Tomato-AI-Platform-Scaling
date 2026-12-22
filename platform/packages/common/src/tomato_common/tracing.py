"""One id that joins every log line of one request, also across services.

The id travels in the standard "traceparent" header (https://www.w3.org/TR/trace-context/).
"""

import re
import uuid
from contextvars import ContextVar

# 00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01  ->  trace_id "4bf92f3577b34da6a3ce929d0e0e4736"
TRACEPARENT = re.compile(r"^00-(?P<trace_id>[0-9a-f]{32})-[0-9a-f]{16}-[0-9a-f]{2}$")

# The standard says that an id of only zeros is not valid.
EMPTY_TRACE_ID = "0" * 32

# A ContextVar has a separate value for each request, although many requests run at the same time.
current_trace_id: ContextVar[str | None] = ContextVar("current_trace_id", default=None)


def choose_trace_id(traceparent: str | None) -> str:
    """Continue the caller's trace if it sent a valid one. Otherwise start a new one."""
    match = TRACEPARENT.match(traceparent or "")
    if match and match["trace_id"] != EMPTY_TRACE_ID:
        return match["trace_id"]
    return uuid.uuid4().hex
