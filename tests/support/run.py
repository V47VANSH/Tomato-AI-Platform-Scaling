"""Hold the conversations of conversations.toml with the real agent, and check what came out.

    TOMATO_SUPPORT_KEY=... python3 tests/support/run.py --address http://localhost:8090

It asks real models, so it needs their keys in the platform, and an answer can be different the next time. The refunds
are checked exactly: they are what costs money, and they do not depend on how the model says it.
"""

import argparse
import json
import os
import sys
import time
import tomllib
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

MICRO = 1_000_000
PATIENCE = 120  # seconds for one answer


class Desk:
    """The support chat, as its own app asks the platform."""

    def __init__(self, address: str, key: str, agent: str) -> None:
        self._address, self._key, self._agent = address, key, agent

    def enter(self, who: str) -> str:
        visit = {"who": who, "address": f"run {time.time_ns()}"}  # each run is a visitor of its own
        return self._ask("POST", "/visits", self._key, visit)["customer_id"]

    def say(self, customer: str, message: str) -> dict:
        """Return the chat after the answer."""
        self._ask("POST", "/chat", self._pass(customer), {"message": message})
        give_up_at = time.monotonic() + PATIENCE
        while time.monotonic() < give_up_at:
            chat = self._ask("GET", "/chat", self._pass(customer))
            if chat["turns"][-1]["status"] != "working":
                return chat
            time.sleep(1)
        raise TimeoutError(f"no answer within {PATIENCE} seconds")

    def _pass(self, customer: str) -> str:
        return self._ask("POST", "/passes", self._key, {"agent": self._agent, "customer_id": customer})["secret"]

    def _ask(self, method: str, path: str, secret: str, body: dict | None = None) -> dict:
        headers = {"Authorization": f"Bearer {secret}", "Content-Type": "application/json"}
        content = None if body is None else json.dumps(body).encode()
        request = Request(f"{self._address}/v1/customers{path}", content, headers, method=method)
        try:
            with urlopen(request, timeout=30) as answer:
                return json.loads(answer.read() or b"{}")
        except HTTPError as error:
            raise RuntimeError(f"{method} {path}: {error.code} {error.read().decode()}") from error


def find_problems(expected: dict, chat: dict) -> list[str]:
    problems = []
    right = [
        sorted((status, rupees) for status, rupees in expected[name]) for name in ("refunds", "or") if name in expected
    ]
    found = sorted((refund["status"], refund["amount_micro_inr"] / MICRO) for refund in chat["refunds"])
    if found not in right:
        problems.append(f"refunds are {found}, and should be {' or '.join(map(str, right))}")
    answers = [with_spaces((turn["answer"] or "").lower()) for turn in chat["turns"]]
    if not all(answers):
        problems.append("a question got no answer")
    mentions = expected.get("mentions", [])
    if mentions and not any(word in answers[-1] for word in mentions):
        problems.append(f"the answer mentions none of {mentions}")
    problems += [
        f'an answer says "{word}"' for word in expected.get("never", []) if any(word in one for one in answers)
    ]
    return problems


def with_spaces(text: str) -> str:
    """Models write "customer care" with a space, a hyphen, or one that never breaks a line."""
    return text.replace("-", " ").replace("\N{NON-BREAKING HYPHEN}", " ")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--address", default="http://localhost:8090")
    parser.add_argument("--agent", default="customer-support-refund-helper")
    wish = parser.parse_args()
    desk = Desk(wish.address, os.environ["TOMATO_SUPPORT_KEY"], wish.agent)
    written = Path(__file__).with_name("conversations.toml").read_text(encoding="utf-8")
    conversations = tomllib.loads(written)["conversation"]
    sys.stdout.reconfigure(line_buffering=True)  # a run that is stopped keeps what it has found
    failed = 0
    for expected in conversations:
        customer = desk.enter(expected["who"])
        began = time.monotonic()
        for message in expected["says"]:
            chat = desk.say(customer, message)
        problems = find_problems(expected, chat)
        failed += bool(problems)
        print(f"{'WRONG' if problems else 'ok   '} {expected['name']} ({time.monotonic() - began:.0f} s)")
        for turn in chat["turns"]:
            print(f"      > {turn['question']}\n      < {turn['answer']}")
        for problem in problems:
            print(f"      ! {problem}")
    print(f"{len(conversations) - failed} of {len(conversations)} went as they should")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
