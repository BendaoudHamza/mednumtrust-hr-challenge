"""Latency and ranking quality of the rerankers on CPU:  python -m nl2sql.benchmark_reranker

Quality: each reviewed paraphrase must find its own example among 10 candidates. The candidates are known by their
main wording only, so that the paraphrase itself is never in the list.
"""

import os
import statistics
import time

os.environ["HF_HUB_OFFLINE"] = "1"
from sentence_transformers import CrossEncoder  # noqa: E402

from core import ollama  # noqa: E402
from nl2sql import source  # noqa: E402

MODELS = ("BAAI/bge-reranker-v2-m3", "BAAI/bge-reranker-base")


def main():
    examples = source.examples()
    main_vectors = ollama.embed([e["question"] for e in examples])
    cases = [(p, e["id"]) for e in examples for p in e["paraphrases"]]
    query_vectors = ollama.embed([c[0] for c in cases])
    top = []
    for v in query_vectors:
        scores = [sum(a * b for a, b in zip(v, m)) for m in main_vectors]
        top.append(sorted(range(len(examples)), key=lambda i: -scores[i])[:10])
    first = [examples[t[0]]["id"] == c[1] for t, c in zip(top, cases)]
    within = [c[1] in {examples[i]["id"] for i in t} for t, c in zip(top, cases)]
    print(f"{len(cases)} paraphrases; own example in the top 10: {statistics.mean(within):.1%}")
    print(f"{'bge-m3 alone':26} first: {statistics.mean(first):.1%}")
    for name in MODELS:
        start = time.perf_counter()
        model = CrossEncoder(name, device="cpu", max_length=256)
        model.predict([("warm", "up")] * 10, show_progress_bar=False)
        load, times, right = time.perf_counter() - start, [], []
        for t, (question, own) in zip(top, cases):
            start = time.perf_counter()
            s = model.predict([(question, examples[i]["question"]) for i in t], show_progress_bar=False)
            times.append((time.perf_counter() - start) * 1000)
            right.append(examples[t[int(s.argmax())]]["id"] == own)
        times.sort()
        print(
            f"{name:26} first: {statistics.mean(right):.1%}  top-10 latency: mean {statistics.mean(times):.0f} ms, "
            f"p95 {times[int(0.95 * (len(times) - 1))]:.0f} ms  load {load:.0f} s"
        )


if __name__ == "__main__":
    main()
