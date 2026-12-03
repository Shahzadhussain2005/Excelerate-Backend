"""Retrieval sanity check: hit@1 / hit@3 / hit@5 / MRR over eval_queries.json (at PART level)."""
import json
import sys

import config
from rag.search import Searcher


def main(**kw):
    s = Searcher(**kw)
    qs = json.loads((config.ROOT / "eval_queries.json").read_text())["queries"]
    ranks, misses = [], []
    for q, gold in qs.items():
        flat = [r["id"] for r, _ in s.search_leaves(q, top_leaves=10)]   # part-level ranking
        rank = next((i + 1 for i, x in enumerate(flat) if x in gold), None)
        ranks.append(rank)
        if rank is None or rank > 3:
            misses.append((q, gold, flat[:4]))
    n = len(ranks)
    hit = lambda k: sum(1 for r in ranks if r and r <= k) / n
    mrr = sum(1 / r for r in ranks if r) / n
    print(f"queries={n}  hit@1={hit(1):.2f}  hit@3={hit(3):.2f}  hit@5={hit(5):.2f}  MRR={mrr:.2f}")
    for q, gold, got in misses:
        print(f"  MISS/low: {q!r}\n     wanted {gold}\n     got    {got}")


if __name__ == "__main__":
    main(use_dense="--no-dense" not in sys.argv, use_reranker="--rerank" in sys.argv)
