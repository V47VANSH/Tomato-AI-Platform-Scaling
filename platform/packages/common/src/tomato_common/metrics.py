"""The numbers every service reports about its requests, for Prometheus.

Labels stay few on purpose: every new value of a label is a new series that Prometheus must store
(docs/decisions/0020-resource-monitoring-v1.md). Team ids never belong here.
"""

from prometheus_client import Counter, Histogram

REQUESTS = Counter("http_requests", "Requests answered", ["route", "status"])
REQUEST_SECONDS = Histogram("http_request_duration_seconds", "Time to answer a request", ["route"])


def count_request(route: str, status: int, seconds: float) -> None:
    REQUESTS.labels(route=route, status=str(status)).inc()
    REQUEST_SECONDS.labels(route=route).observe(seconds)
