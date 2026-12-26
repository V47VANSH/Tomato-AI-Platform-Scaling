"""What stays in the platform of a customer's personal data, after their request? Nothing.

These send invented personal data through the whole running platform, and then search everything that it has kept.
"""

import json
import shlex
import subprocess
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from secrets import choice, randbelow
from typing import NamedTuple

import pytest

REPOSITORY = Path(__file__).resolve().parents[2]
PLATFORM = "http://127.0.0.1:8090"
MOCK_PROVIDER = "http://127.0.0.1:8900"
DIGITS_OF_HINDI = str.maketrans("0123456789", "०१२३४५६७८९")


class Answer(NamedTuple):
    status: int
    text: str
    request_id: str


@dataclass
class Sent:
    mark: str  # a word that is in every question and nowhere else. Where it is found, a question was kept
    answers: list[Answer]
    never: list[str]  # what must not be found anywhere

    @property
    def request_ids(self) -> list[str]:
        return [answer.request_id for answer in self.answers]


@pytest.fixture(scope="module")
def sent() -> Sent:
    """Personal data wherever a caller can write it, in four requests that get an answer and two that are refused."""
    key = json.loads(send("/api/eval/team", b"{}").text)["api_key"]
    personal = invent_personal_data()
    mark = random_letters()
    text = f"{mark}: I am {', '.join(personal)}"
    question = {"model": "auto", "messages": [{"role": "user", "content": text}]}
    in_hindi = [value.translate(DIGITS_OF_HINDI) for value in personal]
    hindi = f"{mark}: मैं {', '.join(in_hindi)} हूँ"
    bodies = [
        json.dumps(question).encode(),
        json.dumps({**question, "stream": True}).encode(),
        json.dumps({**question, "messages": [{"role": "user", "content": hindi}]}, ensure_ascii=False).encode(),
        json.dumps({**question, "model": text}).encode(),  # allowed: an unknown name means the team's own route
        json.dumps({**question, "messages": text}).encode(),  # a text where a list has to be
        text.encode(),  # not even JSON
    ]
    answers = [send("/v1/chat/completions", body, key) for body in bodies]
    never = [key, *personal, *in_hindi]
    return Sent(mark, answers, [*never, *(value.replace(" ", "") for value in never)])


def invent_personal_data() -> list[str]:
    """New for each run, because the disks still hold what other tests have left there."""

    def four_digits() -> str:
        return f"{randbelow(10_000):04}"

    return [
        f"9{four_digits()} 4{four_digits()}",  # phone
        f"{random_letters()}@example.com",
        f"ABCPE{four_digits()}F",  # PAN
        f"2341 {four_digits()} {four_digits()}",  # Aadhaar
    ]


def random_letters() -> str:
    return "".join(choice("abcdefghijklmnop") for _ in range(20))


def send(path: str, body: bytes, key: str = "") -> Answer:
    """An error is an answer too."""
    request = urllib.request.Request(PLATFORM + path, data=body, headers={"Authorization": f"Bearer {key}"})
    try:
        answer = urllib.request.urlopen(request, timeout=30)
    except urllib.error.HTTPError as error:
        answer = error
    with answer:
        return Answer(answer.status, answer.read().decode(), answer.headers["X-Request-Id"])


def compose(*arguments: str) -> str:
    command = ["docker", "compose", *arguments]
    result = subprocess.run(command, cwd=REPOSITORY, capture_output=True, encoding="utf-8", errors="replace")
    assert result.returncode == 0, result.stderr
    return result.stdout


def search_disks(texts: list[str]) -> dict[str, set[str]]:
    """For each service with a disk: which of the texts are in any file there.

    The disks come from compose.yaml, so a new one is never forgotten. We read the files themselves and ask no
    database, because Postgres and Redis also keep a journal of all that was ever written.
    """
    services = json.loads(compose("config", "--format", "json"))["services"]
    found = {}
    for service, settings in services.items():
        folders = [disk["target"] for disk in settings.get("volumes", []) if disk["type"] == "volume"]
        if folders:
            # "-s": Postgres removes files while we read. "true": it is no error if the last text is not found.
            search = f'LC_ALL=C grep -rqsF -e "$text" {shlex.join(folders)} && echo "$text"'
            command = f"for text in {shlex.join(texts)}; do {search}; done; true"
            found[service] = set(compose("exec", "-T", service, "sh", "-c", command).splitlines())
    return found


def test_who_gets_an_answer(sent: Sent) -> None:
    """The other tests rest on this: some requests went the whole way, and some were refused on it."""
    assert [answer.status for answer in sent.answers] == [200, 200, 200, 200, 400, 400]


def test_no_refusal_repeats_it(sent: Sent) -> None:
    """Callers often write our error message into their own log."""
    refusals = "".join(answer.text for answer in sent.answers if answer.status == 400)

    assert "error" in refusals
    assert not [text for text in sent.never if text in refusals]


def test_the_provider_gets_placeholders(sent: Sent) -> None:
    with urllib.request.urlopen(f"{MOCK_PROVIDER}/mock/requests", timeout=30) as answer:
        received = [
            json.dumps(one, ensure_ascii=False) for one in json.load(answer)["requests"] if sent.mark in one["body"]
        ]

    assert len(received) == 4, "one for each request that got an answer"
    for request in received:
        assert all(f"[{kind}_1]" in request for kind in ("PHONE", "EMAIL", "PAN", "AADHAAR"))
        assert not [text for text in sent.never if text in request]


def test_no_disk_has_it(sent: Sent) -> None:
    deadline = time.monotonic() + 60  # a trace reaches the database a second or two after its answer
    while sent.mark not in search_disks([sent.mark])["postgres"]:
        assert time.monotonic() < deadline, "the questions never arrived in the database"

    found = search_disks([sent.mark, *sent.request_ids, *sent.never])

    # A search that finds nothing proves nothing. The questions were in Redis, and a gateway's journal has their ids.
    assert sent.mark in found["redis"]
    assert found["gateway-1"].union(found["gateway-2"]).intersection(sent.request_ids)
    assert not {service: texts for service, texts in found.items() if texts.intersection(sent.never)}


def test_no_log_has_it(sent: Sent) -> None:
    logs = compose("logs", "--no-color", "--since", "10m")

    assert all(request_id in logs for request_id in sent.request_ids), "every request is logged, with its id"
    assert not [text for text in (sent.mark, *sent.never) if text in logs]
