"""Generate original Cambridge 9618-style practice questions from past-paper exemplars.

Pipeline: interpret request -> retrieve diverse exemplars -> blueprint -> Gemini generate
          -> novelty check (embedding or token overlap) -> optional rewrite -> return.
Generated items are practice only; they are never stored as real past papers.
"""
from __future__ import annotations
import json
import re
from dataclasses import dataclass, asdict, field
from datetime import datetime, timezone

import numpy as np

import config
from .gemini_client import generate_json
from .index import search_text, tokenize
from .search import Searcher, Filters
from . import syllabus_store
from .mmr import mmr_select, vectors_for_candidates

DIFFICULTY_MARKS = {
    "easy": (1, 2),
    "medium": (3, 5),
    "hard": (6, 12),
}

BLUEPRINT_SCHEMA = {
    "type": "object",
    "properties": {
        "skills": {"type": "array", "items": {"type": "string"}},
        "command_words": {"type": "array", "items": {"type": "string"}},
        "scenario_type": {"type": "string"},
        "format_notes": {"type": "string"},
        "ms_pattern": {"type": "string"},
        "marks_target": {"type": "integer"},
        "forbidden_reuse": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["skills", "command_words", "scenario_type", "ms_pattern", "marks_target"],
}

QUESTION_SCHEMA = {
    "type": "object",
    "properties": {
        "stem_text": {"type": "string"},
        "qid": {"type": "string"},
        "text": {"type": "string"},
        "marks": {"type": "integer"},
        "ms_text": {"type": "string"},
        "topics": {"type": "array", "items": {"type": "string"}},
        "difficulty_rationale": {"type": "string"},
    },
    "required": ["qid", "text", "marks", "ms_text", "topics"],
}


@dataclass
class GeneratedQuestion:
    stem_text: str
    qid: str
    text: str
    marks: int
    ms_text: str
    topics: list[str]
    difficulty: str
    difficulty_rationale: str
    style_sources: list[str]
    novelty_score: float          # 1 - max cosine (higher = more novel)
    paper: int | None = None
    created_at: str = ""
    model: str = ""
    syllabus_id: str = ""
    topic_status: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class GenerateRequest:
    topic: str
    difficulty: str = "medium"          # easy | medium | hard
    paper: int | None = None
    marks: int | None = None            # overrides difficulty band if set
    n: int = 1
    exemplars: int = 8
    max_retries: int = 2
    syllabus: str | None = None         # active syllabus override


def _load_topics() -> list[dict]:
    path = config.SYLLABUS_TOPICS
    if not path.exists() and (config.ROOT / "syllabus_topics.json").exists():
        path = config.ROOT / "syllabus_topics.json"
    return json.loads(path.read_text(encoding="utf-8"))["topics"]


def _topic_ids(topic_hits: list[dict]) -> list[str]:
    return [t["id"] for t in topic_hits]


def _record_topic_ids(r: dict) -> list[str]:
    ids = []
    for label in r.get("topics") or []:
        m = re.match(r"^(\d+(?:\.\d+)?)\b", str(label))
        if m:
            ids.append(m.group(1))
    return ids


def _allowed_outcomes(req: GenerateRequest, topic_hits: list[dict]) -> list[dict]:
    return syllabus_store.outcomes_for_topics(
        _topic_ids(topic_hits), syllabus_id=req.syllabus, limit=24)


def _primary_status(topic_hits: list[dict], syllabus_id: str | None) -> str:
    if not topic_hits:
        return "stable"
    statuses = [syllabus_store.topic_status(t["id"], syllabus_id).get("status", "stable")
                for t in topic_hits]
    for pref in ("new", "depth_changed", "stable"):
        if pref in statuses:
            return pref
    return statuses[0]


def resolve_topic(query: str) -> list[dict]:
    """Match user topic text to syllabus topic dicts (by id, name, section, keyword)."""
    q = query.lower().strip()
    scored: list[tuple[int, dict]] = []
    for t in _load_topics():
        tid, name, section = t["id"].lower(), t["name"].lower(), t["section"].lower()
        kws = [k.lower() for k in t["keywords"]]
        score = 0
        if q == tid or q.startswith(tid + " ") or q == tid.replace(".", ""):
            score = 100
        elif q == name or name in q or q in name:
            score = 80
        elif q in section or section in q:
            score = 70
        else:
            for k in kws:
                if len(k) < 4:
                    continue
                if q == k or re.search(r"(?<![a-z0-9])" + re.escape(k) + r"(?![a-z0-9])", q):
                    score = max(score, 60 if " " in k else 40)
                elif len(k) >= 5 and (k in q or q in k):
                    score = max(score, 30)
        if score:
            scored.append((score, t))
    scored.sort(key=lambda x: -x[0])
    # keep top band only (avoid e.g. "base" pulling in number systems for "Database")
    if not scored:
        return []
    best = scored[0][0]
    return [t for s, t in scored if s >= best - 20 and s >= 40]


def _marks_band(req: GenerateRequest) -> tuple[int, int]:
    if req.marks is not None:
        return req.marks, req.marks
    return DIFFICULTY_MARKS.get(req.difficulty.lower(), DIFFICULTY_MARKS["medium"])


def _anonymize(text: str) -> str:
    """Strip distinctive proper nouns / years so the model cannot copy scenarios."""
    text = re.sub(r"\b(19|20)\d{2}\b", "YEAR", text)
    text = re.sub(r"\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2}\b", "Name", text, count=3)
    return text


def _exemplar_blob(r: dict) -> str:
    return (
        f"[{r['label']} {r['qid']} · {r['marks']} marks · topics={', '.join(r.get('topics', []))}]\n"
        f"STEM: {_anonymize((r.get('stem_text') or '')[:400])}\n"
        f"QUESTION: {_anonymize(r['text'][:700])}\n"
        f"MARK SCHEME: {_anonymize((r.get('ms_text') or '')[:700])}"
    )


def _topic_ids_match(r: dict, topic_hits: list[dict]) -> bool:
    if not topic_hits:
        return True
    labels = " ".join(r.get("topics") or []).lower()
    return any(t["id"].lower() in labels or t["name"].lower() in labels for t in topic_hits)


def retrieve_exemplars(searcher: Searcher, req: GenerateRequest) -> list[dict]:
    lo, hi = _marks_band(req)
    topic_hits = resolve_topic(req.topic)
    tids = _topic_ids(topic_hits)
    status = _primary_status(topic_hits, req.syllabus)
    sid = syllabus_store.active_syllabus_id(req.syllabus)

    filters = Filters(
        papers=[req.paper] if req.paper else None,
        min_marks=lo,
        max_marks=hi,
    )
    pool_n = max(config.MMR_POOL, req.exemplars * 4)
    hits = searcher.search_leaves(req.topic, filters, top_leaves=pool_n, pool=max(60, pool_n))
    scored = [(r, sc) for r, sc in hits if _topic_ids_match(r, topic_hits)]
    if len(scored) < 3:
        scored = list(hits)

    # Syllabus-aware filter: stable → full use; new/depth_changed → prefer style rules
    full, style_only = [], []
    for r, sc in scored:
        mode = syllabus_store.paper_compatible_with_active(
            r.get("year", 0), _record_topic_ids(r) or tids, sid)
        if mode == "skip":
            continue
        if mode == "full":
            full.append((r, sc))
        else:
            style_only.append((r, sc))

    # New topics: few same-id papers exist — use style_only neighbours
    if status == "new":
        ordered = style_only + full
    else:
        ordered = full + style_only

    # Cap pool size for MMR pairwise cost
    ordered = ordered[: config.MMR_POOL]

    if not config.MMR_ENABLED:
        picked, per_paper = [], {}
        for r, _ in ordered:
            n = per_paper.get(r["paper_key"], 0)
            if n >= config.PER_PAPER_CAP:
                continue
            picked.append(r)
            per_paper[r["paper_key"]] = n + 1
            if len(picked) >= req.exemplars:
                break
        return picked

    # Slightly lower λ for new / depth_changed → more scenario diversity
    lam = config.MMR_LAMBDA_NEW if status in ("new", "depth_changed") else config.MMR_LAMBDA
    vecs = vectors_for_candidates(ordered, searcher)
    return mmr_select(
        ordered,
        req.exemplars,
        lambda_=lam,
        per_paper_cap=config.PER_PAPER_CAP,
        vectors=vecs,
    )


def build_blueprint(exemplars: list[dict], req: GenerateRequest) -> dict:
    lo, hi = _marks_band(req)
    topic_hits = resolve_topic(req.topic)
    topic_line = ", ".join(f'{t["id"]} {t["name"]}' for t in topic_hits) or req.topic
    status = _primary_status(topic_hits, req.syllabus)
    sid = syllabus_store.active_syllabus_id(req.syllabus) or ""
    outcomes = _allowed_outcomes(req, topic_hits)
    outcome_block = syllabus_store.format_outcomes_block(outcomes)
    depth_notes = "; ".join(
        syllabus_store.topic_status(t["id"], sid).get("depth_note") or ""
        for t in topic_hits
    ).strip("; ")
    body = "\n\n---\n\n".join(_exemplar_blob(r) for r in exemplars[:8])
    prompt = f"""You are designing ORIGINAL Cambridge International AS & A Level {config.SUBJECT_NAME} ({config.SUBJECT_CODE}) exam items.

ACTIVE SYLLABUS: {sid or "(not ingested)"}
TOPIC FOCUS: {topic_line}
TOPIC STATUS vs previous syllabus: {status}
{f"DEPTH NOTE: {depth_notes}" if depth_notes else ""}
DIFFICULTY: {req.difficulty} (target marks {lo}-{hi})
PAPER: {req.paper or "any appropriate paper for this topic"}

ALLOWED OUTCOMES (skills MUST come from these — do not test removed/out-of-scope content):
{outcome_block}

Below are STYLE EXEMPLARS from real past papers. Extract a BLUEPRINT only.
Do NOT copy scenarios, names, numbers, tables, or wording.
{"For NEW topics, exemplars are neighbouring style only — invent skills from ALLOWED OUTCOMES." if status == "new" else ""}
{"For DEPTH_CHANGED topics, follow ALLOWED OUTCOMES for depth; use exemplars only for exam format/MS tone." if status == "depth_changed" else ""}

EXEMPLARS:
{body}

Return JSON with:
- skills: 3-6 skills chosen ONLY from ALLOWED OUTCOMES
- command_words: typical verbs (Identify, Describe, Explain, Calculate, Write...)
- scenario_type: short description of a NEW scenario genre (not the exemplar stories)
- format_notes: tables / ER / SQL / short answer / etc.
- ms_pattern: how marks are awarded in the exemplars (e.g. "1 mark per bullet, Max 2")
- marks_target: integer in [{lo}, {hi}]
- forbidden_reuse: distinctive names/numbers/phrases from exemplars that must NOT appear
"""
    return generate_json(prompt, schema=BLUEPRINT_SCHEMA, temperature=0.3)


def _generate_one(blueprint: dict, exemplars: list[dict], req: GenerateRequest,
                  avoid: list[str] | None = None) -> dict:
    lo, hi = _marks_band(req)
    topic_hits = resolve_topic(req.topic)
    topic_labels = [f'{t["id"]} {t["name"]}' for t in topic_hits] or [req.topic]
    status = _primary_status(topic_hits, req.syllabus)
    sid = syllabus_store.active_syllabus_id(req.syllabus) or ""
    outcomes = _allowed_outcomes(req, topic_hits)
    outcome_block = syllabus_store.format_outcomes_block(outcomes)
    style = "\n\n---\n\n".join(_exemplar_blob(r) for r in exemplars[:5])
    avoid_txt = "\n".join(f"- {a}" for a in (avoid or [])[:5]) or "(none yet)"
    prompt = f"""You write ORIGINAL Cambridge {config.SUBJECT_CODE} {config.SUBJECT_NAME} practice questions. You are NOT allowed to paraphrase the exemplars.

ACTIVE SYLLABUS: {sid}
TOPIC STATUS: {status}

BLUEPRINT (follow this):
{json.dumps(blueprint, indent=2)}

ALLOWED OUTCOMES (every tested skill must map to these):
{outcome_block}

TOPIC LABELS TO ATTACH: {topic_labels}
DIFFICULTY: {req.difficulty}
TARGET MARKS: {blueprint.get("marks_target") or lo}-{hi}
PAPER CONTEXT: Paper {req.paper or "1 (theory) unless blueprint says otherwise"}

STYLE EXEMPLARS (structure and mark-scheme tone only — invent a completely new scenario):
{style}

ALREADY GENERATED (do not repeat these ideas):
{avoid_txt}

Rules:
1. New scenario, new names, new data. If it could be recognised as a past question, rewrite.
2. Question wording must match Cambridge command words from the blueprint.
3. ms_text must look like a real mark scheme: bullet points, "1 mark for...", Max N where appropriate.
4. marks must equal the total implied by the mark scheme.
5. Difficulty must match: easy = recall/identify; medium = explain/apply; hard = design/analyse/multi-step.
6. Stay inside ALLOWED OUTCOMES for the active syllabus. Do not test removed content.
7. If TOPIC STATUS is depth_changed, match CURRENT outcome depth — not older shallower/deeper papers.

Return one JSON object with stem_text, qid (e.g. "1(a)"), text, marks, ms_text, topics, difficulty_rationale.
"""
    return generate_json(prompt, schema=QUESTION_SCHEMA, temperature=0.85)


def _token_jaccard(a: str, b: str) -> float:
    ta, tb = set(tokenize(a)), set(tokenize(b))
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def novelty_score(candidate: dict, exemplars: list[dict], searcher: Searcher) -> float:
    """Return 1 - max_similarity (higher is more novel). Uses dense embeddings when available."""
    cand = f"{candidate.get('stem_text', '')}\n{candidate.get('text', '')}"
    sims = []

    if searcher.emb is not None and searcher.encoder is not None:
        # encode candidate as a passage (no query prefix) to compare with stored passages
        cv = searcher.encoder.encode([cand])[0]
        # compare against exemplar records in memory via search_text
        for r in exemplars:
            ev = searcher.encoder.encode([search_text(r, False)])[0]
            sims.append(float(np.dot(cv, ev)))
        if searcher.emb is not None:
            # also check against a sample of the corpus filtered by topic
            qv = searcher.encoder.encode([cand], is_query=True)[0]
            corpus_sims = searcher.emb @ qv
            top = np.partition(corpus_sims, -5)[-5:]
            sims.extend(float(x) for x in top)
    else:
        for r in exemplars:
            ref = f"{r.get('stem_text', '')}\n{r['text']}"
            sims.append(_token_jaccard(cand, ref))

    if not sims:
        return 1.0
    return 1.0 - max(sims)


def _rewrite_more_novel(draft: dict, blueprint: dict, exemplars: list[dict],
                        req: GenerateRequest, reason: str) -> dict:
    style = "\n\n---\n\n".join(_exemplar_blob(r) for r in exemplars[:3])
    prompt = f"""This practice question is TOO SIMILAR to past papers ({reason}).
Rewrite with a completely different scenario and data. Keep the same skills, marks, and MS style.

BLUEPRINT:
{json.dumps(blueprint, indent=2)}

REJECTED DRAFT:
{json.dumps(draft, indent=2)}

STYLE EXEMPLARS (do not copy):
{style}

Return a new JSON object with the same fields.
"""
    return generate_json(prompt, schema=QUESTION_SCHEMA, temperature=0.95)


def generate_questions(req: GenerateRequest, searcher: Searcher | None = None) -> list[GeneratedQuestion]:
    if searcher is None:
        searcher = Searcher(use_dense=config.EMB_FILE.exists(), use_reranker=False, use_llm_expand=False)

    topic_hits = resolve_topic(req.topic)
    sid = syllabus_store.active_syllabus_id(req.syllabus) or ""
    status = _primary_status(topic_hits, req.syllabus)

    exemplars = retrieve_exemplars(searcher, req)
    if not exemplars and status != "new":
        raise RuntimeError(
            f"No past-paper exemplars found for topic={req.topic!r}. "
            "Widen the topic or clear paper/marks filters."
        )
    if not exemplars and status == "new":
        # Allow generation from syllabus outcomes alone for brand-new topics
        exemplars = []

    if not topic_hits and not syllabus_store.load_outcomes():
        pass  # keyword-only generation still works
    elif topic_hits and not _allowed_outcomes(req, topic_hits):
        # Outcomes file missing or topic not in active syllabus
        if sid:
            raise RuntimeError(
                f"No outcomes for {req.topic!r} under {sid}. "
                "Run: python cli.py syllabus  (or pick another --syllabus)"
            )

    blueprint = build_blueprint(exemplars, req) if exemplars or topic_hits else None
    if blueprint is None:
        # Minimal path: still call blueprint with empty exemplars via outcomes-only prompt
        blueprint = build_blueprint([], req)

    lo, hi = _marks_band(req)
    if not (lo <= int(blueprint.get("marks_target", lo)) <= hi):
        blueprint["marks_target"] = (lo + hi) // 2

    out: list[GeneratedQuestion] = []
    avoid_summaries: list[str] = []
    sources = [f"{r['label']} {r['qid']}" for r in exemplars]

    for _ in range(req.n):
        draft = _generate_one(blueprint, exemplars, req, avoid=avoid_summaries)
        nov = novelty_score(draft, exemplars, searcher) if exemplars else 1.0
        tries = 0
        while exemplars and nov < (1.0 - config.NOVELTY_MAX_SIM) and tries < req.max_retries:
            draft = _rewrite_more_novel(
                draft, blueprint, exemplars, req,
                reason=f"novelty={nov:.2f}, max allowed similarity={config.NOVELTY_MAX_SIM}",
            )
            nov = novelty_score(draft, exemplars, searcher)
            tries += 1

        marks = int(draft.get("marks") or blueprint.get("marks_target") or lo)
        marks = max(lo, min(hi, marks))
        gq = GeneratedQuestion(
            stem_text=str(draft.get("stem_text") or ""),
            qid=str(draft.get("qid") or "1(a)"),
            text=str(draft["text"]),
            marks=marks,
            ms_text=str(draft["ms_text"]),
            topics=[str(t) for t in draft.get("topics") or []],
            difficulty=req.difficulty,
            difficulty_rationale=str(draft.get("difficulty_rationale") or ""),
            style_sources=sources,
            novelty_score=round(nov, 3),
            paper=req.paper,
            created_at=datetime.now(timezone.utc).isoformat(),
            model=config.LLM_MODEL,
            syllabus_id=sid,
            topic_status=status,
        )
        out.append(gq)
        avoid_summaries.append(gq.text[:200])
    return out


def save_generated(items: list[GeneratedQuestion], path=None) -> None:
    path = path or config.GENERATED
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        for g in items:
            f.write(json.dumps(g.to_dict(), ensure_ascii=False) + "\n")
