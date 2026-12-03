"""Hybrid retrieval over leaf records.

query -> (expand) -> filter -> BM25 + dense -> RRF fusion -> (cross-encoder rerank) -> group by question
"""
from __future__ import annotations
import hashlib
import json
import os
import re
from dataclasses import dataclass, field

import numpy as np
from rank_bm25 import BM25Okapi

import config
from .index import load_records, search_text, tokenize

from .embedder import BGE_QUERY_PREFIX  # noqa: F401 — kept for callers


@dataclass
class Filters:
    years: list[int] | None = None
    sessions: list[str] | None = None        # on | fm | mj
    papers: list[int] | None = None
    variants: list[int] | None = None
    min_marks: int | None = None
    max_marks: int | None = None
    topic_contains: str | None = None        # e.g. "SQL" or "8.2"

    def ok(self, r: dict) -> bool:
        if self.years and r["year"] not in self.years: return False
        if self.sessions and r["session"] not in self.sessions: return False
        if self.papers and r["paper"] not in self.papers: return False
        if self.variants and r["variant"] not in self.variants: return False
        m = r.get("marks") or 0
        if self.min_marks is not None and m < self.min_marks: return False
        if self.max_marks is not None and m > self.max_marks: return False
        if self.topic_contains:
            t = self.topic_contains.lower()
            if not any(t in x.lower() for x in r.get("topics", [])): return False
        return True


@dataclass
class QuestionHit:
    paper_key: str
    question_no: int
    label: str
    score: float
    leaves: list[dict] = field(default_factory=list)      # matched parts, best first
    reasons: dict = field(default_factory=dict)


class Searcher:
    def __init__(self, use_dense: bool = True, use_reranker: bool = False, use_llm_expand: bool = False):
        self.records = load_records()
        self.by_q: dict[tuple, list[dict]] = {}
        for r in self.records:
            self.by_q.setdefault((r["paper_key"], r["question_no"]), []).append(r)
        self.bm25 = BM25Okapi([tokenize(search_text(r, True)) for r in self.records])

        self.emb = None
        self.encoder = None
        if use_dense and config.EMB_FILE.exists():
            try:
                from .embedder import Embedder
                self.emb = np.load(config.EMB_FILE)
                self.encoder = Embedder()
            except Exception as e:
                print(f"[search] dense disabled: {e}")
        self.reranker = None
        if use_reranker:
            try:
                from sentence_transformers import CrossEncoder
                self.reranker = CrossEncoder(config.RERANK_MODEL)
            except ImportError:
                print("[search] sentence-transformers missing -> reranker disabled")
        self.use_llm_expand = use_llm_expand
        topics_path = config.SYLLABUS_TOPICS
        if not topics_path.exists() and (config.ROOT / "syllabus_topics.json").exists():
            topics_path = config.ROOT / "syllabus_topics.json"
        self._topics = json.loads(topics_path.read_text(encoding="utf-8"))["topics"] if topics_path.exists() else []

    # ----------------------------------------------------------------- expansion
    def expand(self, query: str) -> str:
        """Add syllabus vocabulary so 'pipelining' also finds 'fetch-decode-execute'."""
        q = query.lower()
        extra: list[str] = []
        for t in self._topics:
            names = [t["name"].lower()] + [k.lower() for k in t["keywords"]]
            if any(re.search(r"(?<![a-z0-9])" + re.escape(n) + r"(?![a-z0-9])", q) for n in names):
                extra += [t["name"]] + t["keywords"][:6]
        if self.use_llm_expand:
            extra += self._llm_expand(query)
        return query + " " + " ".join(dict.fromkeys(extra))

    def _llm_expand(self, query: str) -> list[str]:
        from rag.llm_client import generate_text, llm_status

        if llm_status()["provider"] == "none":
            return []
        cache = json.loads(config.EXPAND_CACHE.read_text()) if config.EXPAND_CACHE.exists() else {}
        key = hashlib.sha1(("groq|" + query.lower()).encode()).hexdigest()
        if key not in cache:
            try:
                subj = getattr(config, "SUBJECT_NAME", "Computer Science")
                code = getattr(config, "SUBJECT_CODE", "9618")
                msg = (
                    f"A Cambridge {code} {subj} student searches past papers for: \"{query}\".\n"
                    "List 8 exam-board terms, synonyms or abbreviations that questions/mark schemes on this topic "
                    "would use. Return one comma-separated line, nothing else."
                )
                text = generate_text(msg, temperature=0.2, max_output_tokens=400)
                # Prefer comma-separated; also accept newlines / bullets
                parts = re.split(r"[,\n;]+", text)
                terms = []
                for p in parts:
                    t = re.sub(r"^[\s\-\*\d\.\)\(]+", "", p).strip()
                    if t and len(t) < 60:
                        terms.append(t)
                if not terms:
                    raise RuntimeError(f"empty expand terms from LLM: {text[:200]!r}")
                cache[key] = terms[:12]
                config.EXPAND_CACHE.parent.mkdir(parents=True, exist_ok=True)
                config.EXPAND_CACHE.write_text(json.dumps(cache))
            except Exception as exc:
                print(f"[search] llm expand failed: {exc}", flush=True)
                return []
        return cache[key]

    # -------------------------------------------------------------------- search
    def search_leaves(self, query: str, filters: Filters | None = None, top_leaves: int = 15,
                      pool: int = 40, expand: bool = True, min_rel_bm25: float = 0.25,
                      dense_margin: float = 0.08) -> list[tuple[dict, float]]:
        """Ranked (leaf, score) list. Candidates must pass a relevance gate:
             * BM25 >= min_rel_bm25 x best BM25, or
             * dense cosine within `dense_margin` of the best cosine.
           Gated rankings are fused with Reciprocal Rank Fusion (k=60)."""
        filters = filters or Filters()
        idx = [i for i, r in enumerate(self.records) if filters.ok(r)]
        if not idx:
            return []
        q_exp = self.expand(query) if expand else query

        bm = self.bm25.get_scores(tokenize(q_exp))
        best_bm = max(bm[i] for i in idx)
        bm_rank = []
        if best_bm > 0:
            bm_rank = sorted((i for i in idx if bm[i] >= min_rel_bm25 * best_bm and bm[i] > 0),
                             key=lambda i: -bm[i])[:pool]

        dn_rank: list[int] = []
        if self.emb is not None:
            qv = self.encoder.encode([q_exp], is_query=True)[0]
            sims = self.emb @ qv
            best = max(sims[i] for i in idx)
            dn_rank = sorted((i for i in idx if sims[i] >= best - dense_margin),
                             key=lambda i: -sims[i])[:pool]

        fused: dict[int, float] = {}
        for ranking in (bm_rank, dn_rank):
            for rank, i in enumerate(ranking):
                fused[i] = fused.get(i, 0.0) + 1.0 / (60 + rank + 1)
        ranked = sorted(fused, key=lambda i: -fused[i])

        if self.reranker and ranked:
            cand = ranked[:pool]
            ce = self.reranker.predict([(query, search_text(self.records[i], False)) for i in cand])
            order = sorted(zip(ce, cand), key=lambda x: -x[0])
            return [(self.records[i], float(sc)) for sc, i in order[:top_leaves]]
        return [(self.records[i], fused[i]) for i in ranked[:top_leaves]]

    def search(self, query: str, filters: Filters | None = None, top_questions: int = 8,
               **kw) -> list[QuestionHit]:
        """Group ranked parts by question. Question score = best part + 10% of the other matched parts."""
        leaves = self.search_leaves(query, filters, **kw)
        groups: dict[tuple, QuestionHit] = {}
        for r, sc in leaves:                                   # already best-first
            k = (r["paper_key"], r["question_no"])
            g = groups.setdefault(k, QuestionHit(r["paper_key"], r["question_no"], r["label"], 0.0))
            g.score += sc if not g.leaves else 0.1 * sc
            g.leaves.append(r)
            g.reasons[r["id"]] = sc
        return sorted(groups.values(), key=lambda g: -g.score)[:top_questions]   # leaves stay best-first

    def full_question(self, paper_key: str, question_no: int) -> list[dict]:
        return self.by_q.get((paper_key, question_no), [])
