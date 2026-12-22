from prometheus_client import REGISTRY
from tomato_common.metrics import count_request


def read(name: str, **labels: str) -> float:
    return REGISTRY.get_sample_value(name, labels) or 0


def test_a_request_is_counted_and_timed() -> None:
    count_request("GET /only-here", 200, 0.25)
    count_request("GET /only-here", 200, 0.5)
    count_request("GET /only-here", 503, 1)

    assert read("http_requests_total", route="GET /only-here", status="200") == 2
    assert read("http_requests_total", route="GET /only-here", status="503") == 1
    assert read("http_request_duration_seconds_count", route="GET /only-here") == 3
    assert read("http_request_duration_seconds_sum", route="GET /only-here") == 1.75
