"""The small language model. It writes nothing: it turns a text into 384 numbers. Similar meanings, similar numbers."""

from pathlib import Path
from typing import Literal

import numpy as np
import onnxruntime  # type: ignore[import-untyped]
from tokenizers import Tokenizer

NAME = "multilingual-e5-small-int8"
DIMENSIONS = 384
MOST_PIECES = 512  # the model reads no more of a text. A piece is a short word or a part of a long one

# The model has learned questions and answers with these words in front of them, and wants to see them again.
PREFIXES = {"question": "query: ", "passage": "passage: "}

Kind = Literal["question", "passage"]


class Model:
    def __init__(self, folder: Path, threads: int) -> None:
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = threads
        self._session = onnxruntime.InferenceSession(
            folder / "model_quantized.onnx", options, providers=["CPUExecutionProvider"]
        )
        self._tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json")).compile()

    def embed(self, text: str, kind: Kind) -> list[float]:
        """The result has length one, so two of them can be compared by multiplying them."""
        encoded = self._tokenizer.encode(PREFIXES[kind] + text)
        pieces = np.asarray(encoded.ids, dtype=np.int64)
        if len(pieces) > MOST_PIECES:
            pieces = np.append(pieces[: MOST_PIECES - 1], pieces[-1])  # the last one says that the text is over
        pieces = pieces[np.newaxis]  # the model expects a list of texts
        [states, *_] = self._session.run(
            None, {"input_ids": pieces, "attention_mask": np.ones_like(pieces), "token_type_ids": np.zeros_like(pieces)}
        )
        meaning = np.asarray(states)[0].mean(axis=0)
        numbers: list[float] = (meaning / np.linalg.norm(meaning)).tolist()
        return numbers
