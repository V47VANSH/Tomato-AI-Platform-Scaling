"""How well the judge tells paraphrases from near misses:  uv run python measure.py <folder with its model>"""

import json
import sys
import time
from pathlib import Path

from embedder.judge import Judge

PAIRS = json.loads((Path(__file__).parents[5] / "tests/datasets/same-questions.json").read_text(encoding="utf-8"))

judge = Judge(Path(sys.argv[1]), threads=2)
times = []
scores: dict[str, list[tuple[float, str, str]]] = {}
for kind, pairs in PAIRS.items():
    for first, second in pairs:
        begin = time.perf_counter()
        scores.setdefault(kind, []).append((judge.compare(first, second), first, second))
        times.append((time.perf_counter() - begin) * 1000)

for border in (0.5, 0.7, 0.8, 0.9, 0.95):
    found = {kind: sum(score >= border for score, *_ in all_of) for kind, all_of in scores.items()}
    print(f"at {border}: {found['same']} of {len(PAIRS['same'])} paraphrases, {found['near']} near misses")
print("the most dangerous near misses:")
for score, first, second in sorted(scores["near"], reverse=True)[:5]:
    print(f"  {score:.2f}  {first} | {second}")
times.sort()
print(f"one pair: {times[len(times) // 2]:.0f} ms in the middle, {times[-8]:.0f} ms at the 95th percentile")
