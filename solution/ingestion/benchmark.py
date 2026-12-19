"""Compares the chunking strategies with BM25 only, without any model:  python -m ingestion.benchmark [--misses]

(a) 30 questions written before the extraction code: the right chunk comes from the expected document AND holds the expected answer.
(b) the questions of eval/questions_dev.jsonl that have gold sources: the right chunk comes from a gold document.
The questions are read as questions only, never indexed. Archived documents are left out, as in the real retrieval.
Five fixed chunks hold about four times more text than five sections, so the recall is also given for the same amount of text (BUDGET).
"""
import argparse
import json
import math
import re
import unicodedata
from collections import Counter
from pathlib import Path

from core import corpus

from .validate import OUT

K1, B, TOP = 1.5, 0.75, 5
BUDGET = 800                # tokens given to the model, whatever the number of chunks
STOP = set("le la les l un une des de du d et ou a au aux en dans sur pour par avec est sont il elle on je j tu nous vous ils mon ma mes ce cette ces que qu qui quel quelle "
           "quels quelles se s ne n pas y m t the a an of to is are i my for in on do does how what if".split())


def words(text):
    text = "".join(c for c in unicodedata.normalize("NFD", text.lower()) if not unicodedata.combining(c))
    return [w[:-1] if len(w) > 3 and w[-1] in "sx" else w for w in re.findall(r"[a-z0-9]+", text) if w not in STOP]


class BM25:
    def __init__(self, texts):
        self.docs = [Counter(words(t)) for t in texts]
        self.sizes = [sum(d.values()) for d in self.docs]
        self.mean = sum(self.sizes) / len(self.docs)
        df = Counter(w for d in self.docs for w in d)
        self.idf = {w: math.log(1 + (len(self.docs) - n + 0.5) / (n + 0.5)) for w, n in df.items()}

    def rank(self, question):
        asked = words(question)
        scores = [sum(self.idf[w] * d[w] * (K1 + 1) / (d[w] + K1 * (1 - B + B * size / self.mean)) for w in asked if w in d) for d, size in zip(self.docs, self.sizes)]
        return sorted((i for i, s in enumerate(scores) if s > 0), key=lambda i: (-scores[i], i))


def read(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def questions():
    """-> {set: [(id, question, is_right(chunk))]}"""
    own = [(q["id"], q["question"], lambda c, q=q: c["source_id"] == q["source_id"] and q["evidence"] in c["text"]) for q in read(Path(__file__).with_name("benchmark_questions.jsonl"))]
    dev = [(q["id"], q["question"], lambda c, gold=tuple(q["gold_sources"]): any(g.endswith(c["source_id"]) for g in gold))
           for q in read(corpus.DATA_DIR.parent / "eval" / "questions_dev.jsonl") if q.get("gold_sources")]
    return {"own": own, "dev": dev}


def measure(chunks, asked):
    """-> recall@5, MRR, recall within BUDGET tokens, ids of the questions without a right chunk in the first 5"""
    index = BM25([" ".join(filter(None, (c["title"], c["section"], c["text"]))) for c in chunks])
    ranks, in_budget = [], 0
    for _, question, right in asked:
        ranked = index.rank(question)
        ranks.append(next((r for r, i in enumerate(ranked, 1) if right(chunks[i])), None))
        before = sum(chunks[i]["n_tokens"] for i in ranked[:ranks[-1]]) if ranks[-1] else BUDGET + 1
        in_budget += before <= BUDGET
    return (sum(r is not None and r <= TOP for r in ranks) / len(ranks), sum(1 / r for r in ranks if r) / len(ranks), in_budget / len(ranks),
            [name for (name, _, _), r in zip(asked, ranks) if r is None or r > TOP])


def run(folder=OUT):
    chunks = [c for c in read(Path(folder) / "chunks.jsonl") if c["status"] == "published"]
    return {(strategy, name): (len(asked), *measure([c for c in chunks if c["strategy"] == strategy], asked))
            for strategy in sorted({c["strategy"] for c in chunks}, reverse=True) for name, asked in questions().items()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--misses", action="store_true")
    show = parser.parse_args().misses
    for (strategy, name), (n, recall, mrr, budget, missed) in run().items():
        print(f"{strategy:8} {name:4} n={n:2}  recall@5 {recall:.2f}  MRR {mrr:.2f}  recall within {BUDGET} tokens {budget:.2f}" + (f"  missed: {', '.join(missed)}" if show else ""))
