"""Calibrates the retrieval thresholds on OUR embedding model (README:104):  python -m nl2sql.calibrate

Intra-group: two wordings of the same example. Inter-group: wordings of two different examples.
The pairs "05/05-self", "08/08-self" and "18/18-self" ask the same thing about someone else: they are ignored.
"""

import itertools
import json

import numpy as np

from core import ollama
from nl2sql import source
from nl2sql.text import main_clause, normalize


def percentiles(values):
    return {f"p{p:02}": round(float(np.percentile(values, p)), 4) for p in (1, 5, 50, 95, 99)} | {"pairs": len(values)}


def main():
    wordings = [(e["id"], w) for e in source.examples() for w in [e["question"], *e["paraphrases"]]]
    question = np.array(ollama.embed([normalize(w) for _, w in wordings]))
    clause = np.array(ollama.embed([main_clause(w, ["Lyon", "Emma Ouali"]) for _, w in wordings]))
    stats = {}
    sims = {"normalized": question @ question.T, "normalized_and_clause": (question @ question.T + clause @ clause.T) / 2}
    for name, sim in sims.items():
        intra, inter = [], []
        for i, j in itertools.combinations(range(len(wordings)), 2):
            a, b = wordings[i][0], wordings[j][0]
            if a == b:
                intra.append(sim[i, j])
            elif a.split("-")[0] != b.split("-")[0]:
                inter.append(sim[i, j])
        stats[name] = {"intra": percentiles(intra), "inter": percentiles(inter)}
    out = {
        "normalized_p95_inter": stats["normalized"]["inter"]["p95"],
        "clause_p99_inter": stats["normalized_and_clause"]["inter"]["p99"],
        "expanded_p01_intra": stats["normalized"]["intra"]["p01"],
        "distributions": stats,
    }
    path = source.OURS / "thresholds.json"
    if path.exists():  # keep what nl2sql.rerank_bench measured
        out = {**json.loads(path.read_text(encoding="utf-8")), **out}
    path.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
