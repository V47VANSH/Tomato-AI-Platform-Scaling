from fastapi import FastAPI
from tomato_common.web import create_server


def test_the_server_says_nothing_about_itself_and_keeps_our_logs() -> None:
    config = create_server(FastAPI(), "127.0.0.1", 8000).config

    assert (config.host, config.port) == ("127.0.0.1", 8000)
    assert (config.log_config, config.access_log, config.server_header) == (None, False, False)


def test_the_caller_hangs_up_first() -> None:
    """The proxy keeps an idle connection for 120 seconds, the gateways for 90."""
    assert create_server(FastAPI(), "127.0.0.1", 8000).config.timeout_keep_alive > 120
