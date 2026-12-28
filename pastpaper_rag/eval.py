"""Retrieval sanity check: hit@1 / hit@3 / hit@5 / MRR over a queries JSON file (at PART level).

  python eval.py                                    # eval_queries.json (CS)
  python eval.py --queries eval_physics.json        # any subject's gold file
"""
import argparse
import json
from pathlib import Path

import config
from rag.search import Searcher


def main(path=None, **kw):
    s = Searcher(**kw)
    qs_path = Path(path) if path else (config.ROOT / "eval_queries.json")
    qs = json.loads(qs_path.read_text(encoding="utf-8"))["queries"]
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
    ap = argparse.ArgumentParser()
    ap.add_argument("--queries", help="JSON file with a 'queries' map (default: eval_queries.json)")
    ap.add_argument("--no-dense", action="store_true")
    ap.add_argument("--rerank", action="store_true")
    args = ap.parse_args()
    main(args.queries, use_dense=not args.no_dense, use_reranker=args.rerank)
