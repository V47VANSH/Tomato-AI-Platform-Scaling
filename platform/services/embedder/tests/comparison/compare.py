"""Compare two small language models on our own kind of questions:  python compare.py <folder of a model> ...

Each folder has the files model_quantized.onnx and tokenizer.json. README.md says where they are from and what came out.
"""

import json
import sys
import time
from pathlib import Path

import numpy as np
import onnxruntime  # type: ignore[import-untyped]
from numpy.typing import NDArray
from tokenizers import Tokenizer

CASES = json.loads(Path(__file__).with_name("cases.json").read_text(encoding="utf-8"))

# Each model has learned with its own words in front of a text, and has its own way to say what a whole text means.
E5 = {"question": "query: ", "passage": "passage: ", "pooling": "mean"}
BGE = {"question": "Represent this sentence for searching relevant passages: ", "passage": "", "pooling": "first"}


class Model:
    def __init__(self, folder: Path) -> None:
        self.style = E5 if "e5" in folder.name else BGE
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = 2
        self.session = onnxruntime.InferenceSession(folder / "model_quantized.onnx", options)
        self.tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json")).compile()

    def embed(self, text: str, kind: str) -> NDArray[np.float32]:
        pieces = np.array([self.tokenizer.encode(self.style[kind] + text).ids[:512]], dtype=np.int64)
        values = {"input_ids": pieces, "attention_mask": np.ones_like(pieces), "token_type_ids": np.zeros_like(pieces)}
        wanted = {one.name for one in self.session.get_inputs()}
        states = self.session.run(None, {name: values[name] for name in wanted})[0][0]
        meaning = states.mean(axis=0) if self.style["pooling"] == "mean" else states[0]
        direction: NDArray[np.float32] = meaning / np.linalg.norm(meaning)
        return direction


def look_for_passages(model: Model) -> None:
    """How often the right passage is the best one, and how alike question and passage are."""
    passages = np.array([model.embed(text, "passage") for text in CASES["passages"]])
    right: dict[str, int] = {}
    all_of: dict[str, int] = {}
    in_top_three, scores = 0, []
    for case in CASES["questions"]:
        likeness = passages @ model.embed(case["question"], "question")
        language, best = case["language"], np.argsort(-likeness)
        all_of[language] = all_of.get(language, 0) + 1
        right[language] = right.get(language, 0) + int(best[0] == case["passage"])
        in_top_three += case["passage"] in best[:3]
        scores.append(float(likeness[case["passage"]]))
    for language, count in all_of.items():
        print(f"  {language}: the right passage is the best one {right[language]} of {count} times")
    print(f"  among the best three: {in_top_three} of {len(CASES['questions'])}")
    print(f"  likeness of the right passage: at least {min(scores):.2f}, in the middle {np.median(scores):.2f}")
    kept = {cut: sum(score >= cut for score in scores) for cut in (0.75, 0.77, 0.79)}
    print(f"  right passages that a cut at this likeness would keep: {kept}")
    strangers = [max(passages @ model.embed(text, "question")) for text in CASES["off_topic"]]
    print(f"  likeness of the best passage for something else: {min(strangers):.2f} to {max(strangers):.2f}")


def compare_questions(model: Model, name: str) -> None:
    pairs = [[model.embed(text, "question") for text in pair] for pair in CASES[name]]
    print(f"  {name.replace('_', ' ')}: " + ", ".join(f"{first @ second:.2f}" for first, second in pairs))


def measure_time(model: Model) -> None:
    times = []
    for _ in range(200):
        begin = time.perf_counter()
        model.embed("My biryani came cold, can I get my money back please?", "question")
        times.append((time.perf_counter() - begin) * 1000)
    middle, slow = np.percentile(times, [50, 95])
    print(f"  one question: {middle:.1f} ms in the middle, {slow:.1f} ms at the 95th percentile")


for name in sys.argv[1:]:
    print(Path(name).name)
    small_model = Model(Path(name))
    look_for_passages(small_model)
    compare_questions(small_model, "same_meaning")
    compare_questions(small_model, "near_misses")
    measure_time(small_model)
