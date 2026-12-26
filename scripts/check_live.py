"""Ask a running installation from outside, as a stranger would:

python scripts/check_live.py https://gateway.example https://console.example

The last check asks a real model one short question, with the key of a test team (docs/decisions, "test hook").
"""

import json
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

TRIES = 5
PAUSE_SECONDS = 3
QUESTION = {"model": "auto", "messages": [{"role": "user", "content": "Say hello in one word."}], "max_tokens": 200}


class WrongAnswer(Exception):
    pass


def main():
    gateway, console = (address.rstrip("/") for address in sys.argv[1:3])
    checks = {
        "the gateway answers": lambda: expect(200, f"{gateway}/health"),
        "a request without a key is refused": lambda: expect(401, f"{gateway}/v1/chat/completions", QUESTION),
        "the numbers of the gateway are not for strangers": lambda: expect(404, f"{gateway}/metrics"),
        "the console shows its sign-in page": lambda: expect(200, f"{console}/sign-in"),
        "a model answers a new team": lambda: ask_a_model(gateway),
    }
    failed = [name for name, check in checks.items() if not is_ok(name, check)]
    if failed:
        sys.exit(1)


def is_ok(name, check):
    """Try again a few times: a provider can be busy for a moment."""
    for attempt in range(1, TRIES + 1):
        try:
            check()
        except (WrongAnswer, OSError) as error:
            problem = error
            if attempt < TRIES:
                time.sleep(PAUSE_SECONDS)
        else:
            print("ok    ", name)
            return True
    print("WRONG ", name, "-", problem)
    return False


def ask_a_model(gateway):
    team = json.loads(expect(200, f"{gateway}/api/eval/team", {"rpm": 5, "budget_inr": 1}))
    answer = json.loads(expect(200, f"{gateway}/v1/chat/completions", QUESTION, team["api_key"]))
    if not answer["choices"][0]["message"]["content"]:
        raise WrongAnswer("the answer is empty")


def expect(status, address, body=None, key=None):
    """Return the text of the answer."""
    headers = {"Content-Type": "application/json"} | ({"Authorization": f"Bearer {key}"} if key else {})
    data = None if body is None else json.dumps(body).encode()
    try:
        with urlopen(Request(address, data, headers), timeout=60) as answer:  # noqa: S310  an address of our own
            got, text = answer.status, answer.read()
    except HTTPError as error:
        got, text = error.code, error.read()
    except URLError as error:
        raise OSError(f"{address}: {error.reason}") from error
    if got != status:
        raise WrongAnswer(f"{address} answered {got} and not {status}")
    return text


if __name__ == "__main__":
    main()
