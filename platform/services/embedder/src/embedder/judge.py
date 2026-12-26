"""A second small model. It says whether two questions ask the same, which the likeness of two texts cannot say: "with
nuts" and "without nuts" are alike. It was trained to say whether one sentence follows from another."""

from pathlib import Path

import numpy as np
from tokenizers import Tokenizer

from embedder.session import open_model

MOST_PIECES = 512
HARDLY = 0.5  # sure. Whoever asks us wants much more
FOLLOWS = 1  # the place of "it follows" among its three answers. The others are "it contradicts" and "neither"


class Judge:
    def __init__(self, folder: Path, threads: int) -> None:
        self._session = open_model(folder / "model_quint8_avx2.onnx", threads)
        self._tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json")).compile()

    def compare(self, first: str, second: str) -> float:
        """From 0 to 1: how sure it is that both ask the same. Each must follow from the other, because "a refund for
        groceries" is a refund, and not the other way round."""
        one_way = self._follows(first, second)
        if one_way < HARDLY:
            return one_way  # the other way cannot make it more. Most questions end here, in half of the time
        return min(one_way, self._follows(second, first))

    def _follows(self, first: str, second: str) -> float:
        encoded = self._tokenizer.encode((first, second), padding=None, truncation=None)
        if len(encoded.ids) > MOST_PIECES:
            return 0.0  # it could read only a part of them
        pieces = np.asarray(encoded.ids, dtype=np.int64)[np.newaxis]  # the model expects a list
        [answers] = self._session.run(None, {"input_ids": pieces, "attention_mask": np.ones_like(pieces)})
        weights = np.exp(answers[0] - np.max(answers[0]))
        return float(weights[FOLLOWS] / weights.sum())
