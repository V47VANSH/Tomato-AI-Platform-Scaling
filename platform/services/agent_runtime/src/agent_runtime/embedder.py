"""Our own small model, which turns a text into numbers that stand for its meaning."""

from dataclasses import dataclass
from typing import Literal

import httpx2
from pydantic import BaseModel

LONGEST_WAIT_SECONDS = 60
MOST_AT_ONCE = 32  # texts in one question


class Vectors(BaseModel):
    model: str
    vectors: list[list[float]]


@dataclass(frozen=True)
class Meaning:
    model: str  # only what the same model has made can be compared
    vector: list[float]


class Embedder:
    def __init__(self, http: httpx2.AsyncClient) -> None:
        """http: a client whose base address is that of the embedder."""
        self._http = http

    async def embed(self, kind: Literal["question", "passage"], texts: list[str]) -> list[Meaning]:
        found: list[Meaning] = []
        for start in range(0, len(texts), MOST_AT_ONCE):
            question = {"kind": kind, "texts": texts[start : start + MOST_AT_ONCE]}
            answer = await self._http.post("/embed", json=question)
            answer.raise_for_status()
            vectors = Vectors.model_validate_json(answer.content)
            found += [Meaning(vectors.model, vector) for vector in vectors.vectors]
        return found


def connect_embedder(address: str) -> httpx2.AsyncClient:
    return httpx2.AsyncClient(base_url=address, timeout=LONGEST_WAIT_SECONDS, trust_env=False)
