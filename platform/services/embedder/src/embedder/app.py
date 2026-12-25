"""The two addresses of the embedder. Only our own services reach it, so it asks nobody who they are."""

import asyncio
from typing import Annotated, Protocol

from fastapi import FastAPI
from pydantic import BaseModel, Field, StringConstraints
from tomato_common.web import add_metrics_page, create_app

from embedder.model import NAME, Kind

Text = Annotated[str, StringConstraints(min_length=1, max_length=20_000)]


class Embedder(Protocol):
    def embed(self, text: str, kind: Kind) -> list[float]: ...


class Comparer(Protocol):
    def compare(self, first: str, second: str) -> float: ...


class Question(BaseModel):
    kind: Kind
    texts: Annotated[list[Text], Field(min_length=1, max_length=64)]


class Answer(BaseModel):
    model: str  # vectors of different models cannot be compared
    vectors: list[list[float]]  # in the order of the texts


class Comparison(BaseModel):
    question: Text
    others: Annotated[list[Text], Field(min_length=1, max_length=5)]


class Judgement(BaseModel):
    same: list[float]  # for each of the others, from 0 to 1: how sure we are that it asks the same


def create_embedder(model: Embedder, judge: Comparer, at_once: int) -> FastAPI:
    app = create_app("Tomato embedder")
    add_metrics_page(app)
    places = asyncio.Semaphore(at_once)

    async def embed(text: str, kind: Kind) -> list[float]:
        async with places:
            # In a thread, because this process would otherwise answer nobody else meanwhile.
            return await asyncio.to_thread(model.embed, text, kind)

    @app.post("/embed")
    async def embed_all(question: Question) -> Answer:
        vectors = [await embed(text, question.kind) for text in question.texts]
        return Answer(model=NAME, vectors=vectors)

    @app.post("/compare")
    async def compare(comparison: Comparison) -> Judgement:
        same = []
        for other in comparison.others:
            async with places:
                same.append(await asyncio.to_thread(judge.compare, comparison.question, other))
        return Judgement(same=same)

    return app
