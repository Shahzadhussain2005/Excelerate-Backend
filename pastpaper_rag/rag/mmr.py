"""Maximal Marginal Relevance (MMR) for diversified leaf selection.

score(d) = λ · rel(d, q) − (1−λ) · max_{d' in S} sim(d, d')

rel = retrieval score (RRF / hybrid), min-max normalized to [0, 1].
sim = dense cosine when embeddings exist, else token Jaccard on search_text.
"""
from __future__ import annotations
import numpy as np

from .index import search_text, tokenize


def _token_jaccard(a: str, b: str) -> float:
    ta, tb = set(tokenize(a)), set(tokenize(b))
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def _normalize_relevance(scores: list[float]) -> list[float]:
    if not scores:
        return []
    lo, hi = min(scores), max(scores)
    if hi - lo < 1e-12:
        return [1.0] * len(scores)
    return [(s - lo) / (hi - lo) for s in scores]


def _pairwise_matrix(records: list[dict], vectors: np.ndarray | None) -> np.ndarray:
    n = len(records)
    if vectors is not None and len(vectors) == n:
        # rows L2-normalized -> cosine = dot
        return vectors @ vectors.T
    mats = np.zeros((n, n), dtype=np.float32)
    texts = [search_text(r, False) for r in records]
    for i in range(n):
        mats[i, i] = 1.0
        for j in range(i + 1, n):
            s = _token_jaccard(texts[i], texts[j])
            mats[i, j] = mats[j, i] = s
    return mats


def mmr_select(
    candidates: list[tuple[dict, float]],
    k: int,
    *,
    lambda_: float = 0.65,
    per_paper_cap: int = 2,
    vectors: np.ndarray | None = None,
) -> list[dict]:
    """Pick up to `k` leaves maximizing MMR under a per-paper cap.

    `candidates` is (record, relevance_score) in any order; higher score = more relevant.
    `vectors` optional (n, dim) aligned with candidates — dense embeddings for sim.
    """
    if k <= 0 or not candidates:
        return []
    records = [r for r, _ in candidates]
    raw_scores = [float(s) for _, s in candidates]
    rel = _normalize_relevance(raw_scores)
    sim = _pairwise_matrix(records, vectors)
    lam = float(min(1.0, max(0.0, lambda_)))

    selected: list[int] = []
    per_paper: dict[str, int] = {}
    remaining = set(range(len(records)))

    while len(selected) < k and remaining:
        best_i, best_score = None, -1e18
        for i in remaining:
            pk = records[i].get("paper_key", "")
            if per_paper_cap > 0 and per_paper.get(pk, 0) >= per_paper_cap:
                continue
            if not selected:
                # first pick: pure relevance
                score = rel[i]
            else:
                max_sim = max(float(sim[i, j]) for j in selected)
                score = lam * rel[i] - (1.0 - lam) * max_sim
            if score > best_score:
                best_score, best_i = score, i
        if best_i is None:
            break  # every remaining leaf hit the paper cap
        selected.append(best_i)
        remaining.remove(best_i)
        pk = records[best_i].get("paper_key", "")
        per_paper[pk] = per_paper.get(pk, 0) + 1

    return [records[i] for i in selected]


def vectors_for_candidates(candidates: list[tuple[dict, float]], searcher) -> np.ndarray | None:
    """Look up stored dense vectors for candidate leaves (aligned with candidates)."""
    emb = getattr(searcher, "emb", None)
    if emb is None:
        return None
    id_to_i = {r["id"]: i for i, r in enumerate(searcher.records)}
    rows = []
    for r, _ in candidates:
        i = id_to_i.get(r["id"])
        if i is None or i >= len(emb):
            return None
        rows.append(emb[i])
    return np.stack(rows, axis=0)
