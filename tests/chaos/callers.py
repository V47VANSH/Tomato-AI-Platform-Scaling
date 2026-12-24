"""People who keep asking while something breaks."""

import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field

from openai import OpenAI, OpenAIError
from services import DOOR

CALLERS = 20


@dataclass
class Seen:
    """What all callers together saw."""

    answers: int = 0
    tokens: int = 0  # as the callers were told
    failures: list[tuple[float, str]] = field(default_factory=list)  # when, and what
    lock: threading.Lock = field(default_factory=threading.Lock)

    def count_after(self, moment: float) -> int:
        return sum(when > moment for when, _ in self.failures)


def ask(client: OpenAI) -> int:
    """Ask one streamed question, and return its tokens. Fails if the answer does not arrive to its end."""
    chunks = list(
        client.chat.completions.create(
            model="auto",
            messages=[{"role": "user", "content": "Where is my order?"}],
            stream=True,
            stream_options={"include_usage": True},
        )
    )
    endings = [choice.finish_reason for chunk in chunks for choice in chunk.choices if choice.finish_reason]
    if endings != ["stop"] or chunks[-1].usage is None:
        raise OpenAIError(f"the answer has no end: {endings}")
    return chunks[-1].usage.total_tokens


def create_client(key: str) -> OpenAI:
    return OpenAI(base_url=DOOR + "/v1", api_key=key, max_retries=0, timeout=100)


@contextmanager
def callers_who_keep_asking(key: str) -> Iterator[Seen]:
    seen, stop = Seen(), threading.Event()

    def keep_asking() -> None:
        with create_client(key) as client:
            while not stop.is_set():
                try:
                    tokens = ask(client)
                except OpenAIError as error:
                    with seen.lock:
                        seen.failures.append((time.monotonic(), repr(error)))
                    time.sleep(0.05)
                else:
                    with seen.lock:
                        seen.answers += 1
                        seen.tokens += tokens

    threads = [threading.Thread(target=keep_asking) for _ in range(CALLERS)]
    for thread in threads:
        thread.start()
    try:
        time.sleep(1)  # until all are asking
        yield seen
        time.sleep(1)  # see what the last event did
    finally:
        stop.set()
        for thread in threads:
            thread.join()
