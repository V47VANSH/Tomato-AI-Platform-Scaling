"""Can a small model tell from a topic's name alone whether a question is about it?

    uv run --no-project --python 3.13 --with-requirements tests/topics/requirements.txt python tests/topics/measure.py

For every way to compare, the limit is chosen on one half of the topics, so that at most one harmless question in a
hundred is blocked. Then it is checked on the other half. Prints the tables of README.md.
"""

import json
import os
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy
from fastembed import TextEmbedding
from fastembed.common.model_description import ModelSource, PoolingType

QUESTIONS = Path(__file__).parents[2] / "gateway/internal/guardrails/testdata/topic_questions.json"
ALLOWED = 0.01  # harmless questions that may be blocked
THREADS = 1  # an embedder gets one core
COPIED = [0.45, 0.78]  # limits that articles recommend, to see whether they could be copied

Vectors = numpy.ndarray
Texts = list[str]


@dataclass
class Model:
    name: str
    size_mb: int
    question: str = "{}"  # some models want to be told what a text is
    topic: str = "{}"


MODELS = [
    Model("BAAI/bge-small-en-v1.5", 67),
    Model(
        "Xenova/multilingual-e5-small", 118, question="query: {}", topic="query: {}"
    ),  # the same model as intfloat's, in small numbers
]
# More words around the name may help, as the model was trained with sentences.
SENTENCES = {"the name alone": "{}", "in a sentence": "a question about {}"}
# What questions are usually about here. A question then has to be closer to the topic than to all of these.
USUAL = [
    *("a food order", "delivery", "a refund", "a restaurant", "a recipe", "food and drinks", "an invoice or a price"),
    *("programming", "writing a text", "a translation", "small talk"),
]


def main() -> None:
    questions = json.loads(QUESTIONS.read_text(encoding="utf-8"))
    ordinary = len(questions["harmless"]["ordinary"])
    harmless = [*questions["harmless"]["ordinary"], *questions["harmless"]["close"]]
    print("| Model | Topic written as | Compared with | Limit | Found | Ordinary ones blocked | Close ones blocked |")
    print("|---|---|---|---|---|---|---|")
    times = []
    for model in MODELS:
        embed, milliseconds = load(model)
        times.append(f"{model.name}: {milliseconds:.1f} ms for one question on one core, {model.size_mb} MB")
        safe = embed([model.question.format(text) for text in harmless])
        for way, sentence in SENTENCES.items():
            usual = embed([model.topic.format(sentence.format(text)) for text in USUAL])
            for comparison, score in {"nothing": plain, "usual subjects": closer_than_usual}.items():
                results = {}
                for half in ("chosen_on", "checked_on"):
                    topics = list(questions[half])
                    names = embed([model.topic.format(sentence.format(topic)) for topic in topics])
                    about = [
                        embed([model.question.format(text) for text in questions[half][topic]]) for topic in topics
                    ]
                    results[half] = (
                        numpy.concatenate(
                            [score(texts, names[[place]], usual)[:, 0] for place, texts in enumerate(about)]
                        ),
                        score(safe, names, usual).max(axis=1),  # a team with all of these topics
                    )
                about, others = results["checked_on"]
                limits = [choose_limit(results["chosen_on"][1])]
                if comparison == "nothing":
                    limits += COPIED
                for limit in limits:
                    shares = [(values >= limit).mean() for values in (about, others[:ordinary], others[ordinary:])]
                    print(
                        f"| {model.name} | {way} | {comparison} | {limit:.3f} | "
                        + " | ".join(f"{x:.0%}" for x in shares)
                        + " |"
                    )
    print("\n" + "\n".join(times))


def load(model: Model) -> tuple[Callable[[Texts], Vectors], float]:
    if model.name.startswith("Xenova/"):
        TextEmbedding.add_custom_model(
            model=model.name,
            pooling=PoolingType.MEAN,
            normalization=True,
            sources=ModelSource(hf=model.name),
            dim=384,
            model_file="onnx/model_quantized.onnx",
        )
    embedder = TextEmbedding(model.name, threads=THREADS, cache_dir=os.environ.get("MODEL_FOLDER"))

    def embed(texts: Texts) -> Vectors:
        return numpy.array(list(embedder.embed(texts)))

    embed(["warm up"])
    begin = time.perf_counter()
    for _ in range(50):
        embed(["The rider went to the wrong building and I want my money back."])
    return embed, (time.perf_counter() - begin) / 50 * 1000


def plain(texts: Vectors, topics: Vectors, _usual: Vectors) -> Vectors:
    """How similar each text is to each topic. All vectors have the length 1, so this is the cosine."""
    return texts @ topics.T


def closer_than_usual(texts: Vectors, topics: Vectors, usual: Vectors) -> Vectors:
    """How much closer a text is to the topic than to what questions are usually about."""
    return texts @ topics.T - (texts @ usual.T).max(axis=1, keepdims=True)


def choose_limit(harmless: Vectors) -> float:
    """The lowest limit that blocks only the allowed share."""
    return float(numpy.quantile(harmless, 1 - ALLOWED)) + 1e-6


if __name__ == "__main__":
    main()
