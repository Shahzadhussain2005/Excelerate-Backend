"""HTTP API for past-paper RAG (retrieval).

Run from this directory (or via npm script):
  uvicorn server:app --host 127.0.0.1 --port 8790

Endpoints:
  GET  /health
  GET  /subjects
  GET  /catalogue
  GET  /question
  POST /search
"""
from __future__ import annotations

import importlib
import os
import sys
from collections import Counter
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

app = FastAPI(title="Excelerate Past-Paper RAG", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class SearchBody(BaseModel):
    query: str = Field(..., min_length=1)
    subject: str = Field("cs", description="cs | physics")
    years: Optional[list[int]] = None
    papers: Optional[list[int]] = None
    sessions: Optional[list[str]] = None
    min_marks: Optional[int] = None
    topic: Optional[str] = None
    top_questions: int = Field(8, ge=1, le=50)
    use_dense: bool = True
    use_reranker: bool = False
    use_llm_expand: bool = False


def _normalize_subject(raw: str) -> str:
    s = (raw or "cs").strip().lower()
    if s in ("9618", "computer science", "computer_science"):
        return "cs"
    if s in ("9702",):
        return "physics"
    if s not in ("cs", "physics"):
        raise HTTPException(400, f"Unknown subject: {raw}")
    return s


def _bind_subject(subject: str) -> None:
    os.environ["SUBJECT"] = subject
    import config

    importlib.reload(config)
    from ingest import tagger

    tagger.reload_topics()


@lru_cache(maxsize=8)
def get_searcher(subject: str, use_dense: bool, use_reranker: bool, use_llm_expand: bool):
    _bind_subject(subject)
    try:
        from rag.search import Searcher
    except ModuleNotFoundError as exc:
        raise HTTPException(
            503,
            f"RAG dependency missing ({exc.name}). Run: npm run rag:install",
        ) from exc

    try:
        return Searcher(
            use_dense=use_dense,
            use_reranker=use_reranker,
            use_llm_expand=use_llm_expand,
        )
    except FileNotFoundError as exc:
        raise HTTPException(
            503,
            f"No index for subject '{subject}'. Run: python cli.py --subject {subject} ingest --no-llm",
        ) from exc


def _leaf_public(r: dict) -> dict[str, Any]:
    """Return a JSON-safe leaf without huge unused fields."""
    return {
        "id": r.get("id"),
        "qid": r.get("qid"),
        "paper_key": r.get("paper_key"),
        "question_no": r.get("question_no"),
        "label": r.get("label"),
        "year": r.get("year"),
        "paper": r.get("paper"),
        "session": r.get("session"),
        "session_name": r.get("session_name"),
        "marks": r.get("marks"),
        "topics": r.get("topics") or [],
        "text": r.get("text") or r.get("qp_text") or "",
        "ms_text": r.get("ms_text") or "",
        "images": r.get("images") or [],
        "ms_images": r.get("ms_images") or [],
        "stem_images": r.get("stem_images") or [],
    }


def _subject_index_stats(subject_key: str, info: dict) -> dict:
    out = ROOT / "data" / info["dir"] / "out"
    papers = ROOT / "data" / info["dir"] / "pastpapers"
    records = out / "records.jsonl"
    emb = out / "embeddings.npy"
    record_count = 0
    if records.exists():
        with open(records, encoding="utf-8") as f:
            record_count = sum(1 for line in f if line.strip())
    emb_shape = None
    if emb.exists():
        try:
            import numpy as np

            arr = np.load(emb, mmap_mode="r")
            emb_shape = list(arr.shape)
        except Exception:
            emb_shape = "unreadable"
    paper_pdfs = 0
    if papers.exists():
        paper_pdfs = sum(1 for _ in papers.rglob("*.pdf"))
    return {
        "id": subject_key,
        "code": info["code"],
        "name": info["name"],
        "has_index": records.exists(),
        "has_embeddings": emb.exists() and emb_shape is not None,
        "records": record_count,
        "embeddings_shape": emb_shape,
        "pastpaper_pdfs": paper_pdfs,
        "data_dir": str(ROOT / "data" / info["dir"]),
    }


def _dense_runtime_ready() -> dict:
    """True when query embedder can load (needed to search against embeddings.npy)."""
    try:
        import importlib.util as u

        has_fe = u.find_spec("fastembed") is not None
        has_st = u.find_spec("sentence_transformers") is not None
        return {
            "query_encoder": "fastembed" if has_fe else ("sentence-transformers" if has_st else None),
            "ready": bool(has_fe or has_st),
        }
    except Exception as exc:
        return {"query_encoder": None, "ready": False, "error": str(exc)}


def _vector_store_status() -> dict:
    """Dense retrieval uses embeddings.npy. Optional Qdrant URL is reported if configured."""
    import config

    qdrant_url = getattr(config, "QDRANT_URL", None) or os.getenv("QDRANT_URL")
    qdrant = {"configured": bool(qdrant_url), "url": qdrant_url, "reachable": False}
    if qdrant_url:
        try:
            from qdrant_client import QdrantClient

            client = QdrantClient(
                url=qdrant_url,
                api_key=getattr(config, "QDRANT_API_KEY", None) or os.getenv("QDRANT_API_KEY"),
                timeout=3,
            )
            client.get_collections()
            qdrant["reachable"] = True
        except Exception as exc:
            qdrant["error"] = str(exc)
    return {
        "active": "embeddings.npy",
        "note": "Hybrid BM25 + dense over local embeddings.npy (Qdrant optional, not required).",
        "qdrant": qdrant,
    }


def _topic_needles(raw: str | None) -> list[str]:
    if not raw:
        return []
    parts = []
    for chunk in raw.replace(",", "|").split("|"):
        needle = chunk.strip().lower()
        if needle:
            parts.append(needle)
    return parts


def _matches_topics(record: dict, needles: list[str]) -> bool:
    if not needles:
        return True
    tags = [str(t).lower() for t in (record.get("topics") or [])]
    return any(any(n in tag for tag in tags) for n in needles)


def _difficulty_for_marks(marks: int | None) -> str:
    m = marks or 0
    if m <= 2:
        return "Easy"
    if m <= 5:
        return "Medium"
    return "Hard"


def _group_questions(records: list[dict]) -> list[dict]:
    grouped: dict[tuple, dict] = {}
    for r in records:
        key = (r.get("paper_key"), r.get("question_no"))
        if key[0] is None or key[1] is None:
            continue
        entry = grouped.get(key)
        text = (r.get("text") or r.get("qp_text") or "").strip()
        ms = (r.get("ms_text") or "").strip()
        if not entry:
            marks = r.get("marks") or 0
            grouped[key] = {
                "paper_key": r["paper_key"],
                "question_no": r["question_no"],
                "year": r.get("year"),
                "paper": r.get("paper"),
                "session": r.get("session"),
                "session_name": r.get("session_name"),
                "label": r.get("label") or "",
                "marks": marks,
                "topics": list(r.get("topics") or []),
                "stem_parts": [text] if text else [],
                "ms_parts": [ms] if ms else [],
            }
            continue
        entry["marks"] = (entry.get("marks") or 0) + (r.get("marks") or 0)
        for t in r.get("topics") or []:
            if t not in entry["topics"]:
                entry["topics"].append(t)
        if text and text not in entry["stem_parts"]:
            entry["stem_parts"].append(text)
        if ms and ms not in entry["ms_parts"]:
            entry["ms_parts"].append(ms)

    out = []
    for entry in grouped.values():
        stem = "\n\n".join(entry.pop("stem_parts")).strip() or entry["label"]
        ms_text = "\n\n".join(entry.pop("ms_parts")).strip()
        marks = entry.get("marks") or 0
        year = entry.get("year")
        paper = entry.get("paper")
        source = entry.get("label") or (
            f"{year} Paper {paper}" if year and paper else (str(year) if year else "Past paper")
        )
        out.append(
            {
                **entry,
                "stem": stem,
                "ms_text": ms_text,
                "difficulty": _difficulty_for_marks(marks),
                "source": source,
            }
        )
    out.sort(
        key=lambda q: (
            -(q.get("year") or 0),
            q.get("paper") or 0,
            q.get("question_no") or 0,
        )
    )
    return out


@app.get("/health")
def health():
    from rag.llm_client import llm_status
    import config

    subjects = [_subject_index_stats(k, info) for k, info in config.SUBJECTS.items()]
    return {
        "ok": True,
        "data": {
            "status": "ok",
            "service": "excelerate-rag",
            "root": str(ROOT),
            "llm": llm_status(),
            "dense": _dense_runtime_ready(),
            "vector_store": _vector_store_status(),
            "subjects": subjects,
        },
    }


@app.get("/subjects")
def subjects():
    import config

    return {
        "ok": True,
        "data": [_subject_index_stats(key, info) for key, info in config.SUBJECTS.items()],
    }


@app.get("/catalogue")
def catalogue(
    subject: str = Query("cs"),
    topic: Optional[str] = Query(
        None,
        description="Substring match against syllabus tags. Use | for OR (e.g. SQL|database).",
    ),
    year: Optional[int] = Query(None),
    paper: Optional[int] = Query(None),
    limit: int = Query(120, ge=1, le=400),
    offset: int = Query(0, ge=0),
):
    """Browse past-paper questions from the embeddings-backed records index."""
    subject_key = _normalize_subject(subject)
    # Dense encoder not required for catalogue browse — records + embeddings.npy stay on disk.
    searcher = get_searcher(subject_key, use_dense=False, use_reranker=False, use_llm_expand=False)
    if not searcher.records:
        raise HTTPException(503, f"Empty index for {subject_key}")

    needles = _topic_needles(topic)
    filtered = []
    for r in searcher.records:
        if year is not None and r.get("year") != year:
            continue
        if paper is not None and r.get("paper") != paper:
            continue
        if not _matches_topics(r, needles):
            continue
        filtered.append(r)

    questions = _group_questions(filtered)
    years = sorted({q["year"] for q in questions if q.get("year")}, reverse=True)
    papers = sorted({q["paper"] for q in questions if q.get("paper") is not None})
    year_counts = Counter(q["year"] for q in questions if q.get("year"))
    total = len(questions)
    page = questions[offset : offset + limit]

    return {
        "ok": True,
        "data": {
            "subject": subject_key,
            "topic": topic,
            "vector_store": "embeddings.npy",
            "total": total,
            "offset": offset,
            "limit": limit,
            "facets": {
                "years": years,
                "papers": papers,
                "year_counts": {str(k): v for k, v in sorted(year_counts.items())},
            },
            "questions": [
                {
                    "id": f"rag:{subject_key}:{q['paper_key']}:q{q['question_no']}",
                    "paper_key": q["paper_key"],
                    "question_no": q["question_no"],
                    "year": q.get("year"),
                    "paper": q.get("paper"),
                    "session": q.get("session"),
                    "label": q.get("label"),
                    "marks": q.get("marks") or 0,
                    "difficulty": q.get("difficulty"),
                    "source": q.get("source"),
                    "stem": q.get("stem") or "",
                    "ms_text": q.get("ms_text") or "",
                    "topics": q.get("topics") or [],
                }
                for q in page
            ],
        },
    }


@app.get("/question")
def question(
    paper_key: str = Query(...),
    question_no: int = Query(...),
    subject: str = Query("cs"),
):
    subject_key = _normalize_subject(subject)
    searcher = get_searcher(subject_key, use_dense=False, use_reranker=False, use_llm_expand=False)
    leaves = searcher.full_question(paper_key, question_no)
    if not leaves:
        raise HTTPException(404, "Question not found in RAG index")
    grouped = _group_questions(leaves)
    q = grouped[0]
    return {
        "ok": True,
        "data": {
            "id": f"rag:{subject_key}:{q['paper_key']}:q{q['question_no']}",
            "subject": subject_key,
            "paper_key": q["paper_key"],
            "question_no": q["question_no"],
            "year": q.get("year"),
            "paper": q.get("paper"),
            "session": q.get("session"),
            "label": q.get("label"),
            "marks": q.get("marks") or 0,
            "difficulty": q.get("difficulty"),
            "source": q.get("source"),
            "stem": q.get("stem") or "",
            "ms_text": q.get("ms_text") or "",
            "topics": q.get("topics") or [],
            "leaves": [_leaf_public(leaf) for leaf in leaves],
        },
    }


@app.post("/search")
def search(body: SearchBody):
    subject = _normalize_subject(body.subject)
    searcher = get_searcher(subject, body.use_dense, body.use_reranker, body.use_llm_expand)
    if not searcher.records:
        raise HTTPException(503, f"Empty index for {subject}")

    from rag.search import Filters

    filters = Filters(
        years=body.years,
        papers=body.papers,
        sessions=body.sessions,
        min_marks=body.min_marks,
        topic_contains=body.topic,
    )
    hits = searcher.search(body.query, filters, top_questions=body.top_questions)
    return {
        "ok": True,
        "data": {
            "subject": subject,
            "query": body.query,
            "count": len(hits),
            "dense": searcher.emb is not None,
            "vector_store": "embeddings.npy" if searcher.emb is not None else None,
            "results": [
                {
                    "paper_key": h.paper_key,
                    "question_no": h.question_no,
                    "label": h.label,
                    "score": h.score,
                    "leaves": [_leaf_public(leaf) for leaf in h.leaves],
                    "reasons": h.reasons,
                }
                for h in hits
            ],
        },
    }


@app.get("/search")
def search_get(
    q: str = Query(..., min_length=1),
    subject: str = Query("cs"),
    top: int = Query(8, ge=1, le=50),
    dense: bool = Query(True),
):
    return search(
        SearchBody(query=q, subject=subject, top_questions=top, use_dense=dense)
    )


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("RAG_PORT", "8790"))
    uvicorn.run("server:app", host="127.0.0.1", port=port, reload=False)
