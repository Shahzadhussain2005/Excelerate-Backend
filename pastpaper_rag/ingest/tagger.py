"""Attach syllabus topics + keywords to every leaf record.

Two taggers:
  * keyword_tag  - offline, deterministic, uses syllabus_topics.json (always available)
  * llm_tag      - Claude reads the question + mark scheme and picks topics from the same list,
                   adds synonyms and a one-line summary. Results are cached on disk.
"""
from __future__ import annotations
import hashlib
import json
import os
import re
from pathlib import Path

import config

def _load_topics() -> list[dict]:
    path = config.SYLLABUS_TOPICS
    if not path.exists() and (config.ROOT / "syllabus_topics.json").exists():
        path = config.ROOT / "syllabus_topics.json"
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))["topics"]


TOPICS: list[dict] = []
TOPIC_BY_ID: dict = {}
_KW_CACHE: dict = {}


def _kw_re(kw: str):
    # whole-word, case-insensitive; keep short all-caps terms (AND, OR, OS) case-sensitive
    flags = 0 if (kw.isupper() and len(kw) <= 4) else re.I
    return re.compile(r"(?<![A-Za-z0-9])" + re.escape(kw) + r"(?![A-Za-z0-9])", flags)


def reload_topics() -> None:
    global TOPICS, TOPIC_BY_ID, _KW_CACHE
    TOPICS = _load_topics()
    TOPIC_BY_ID = {t["id"]: t for t in TOPICS}
    _KW_CACHE = {t["id"]: [(k, _kw_re(k)) for k in t["keywords"]] for t in TOPICS}


reload_topics()


def keyword_tag(rec: dict, max_topics: int = 2) -> dict:
    norm = lambda t: t.replace("\u2019", "'").replace("\u2018", "'")      # curly -> straight apostrophes
    q_text = norm(rec["text"] + "\n" + rec.get("stem_text", "")[:600])
    ms_text = norm(rec.get("ms_text", ""))
    scored = []
    for t in TOPICS:
        score, hit = 0.0, []
        for kw, rx in _KW_CACHE[t["id"]]:
            n_q = len(rx.findall(q_text))
            n_m = len(rx.findall(ms_text))
            if n_q or n_m:
                hit.append(kw)
                score += 2 * min(n_q, 2) + min(n_m, 2) + (1 if " " in kw else 0)
        if score >= 2:
            scored.append((score, t, hit))
    scored.sort(key=lambda x: -x[0])
    top = scored[:max_topics]
    return dict(
        topics=[f'{t["id"]} {t["name"]}' for _, t, _ in top],
        keywords=sorted({k for _, _, h in top for k in h}),
        summary="",
        tag_source="keywords",
    )


# --------------------------------------------------------------------------- LLM

PROMPT = """You tag Cambridge International AS & A Level Computer Science (9618) exam questions for a search engine.

SYLLABUS TOPICS (choose only from these ids):
{topics}

For EACH part below return JSON. Use only topic ids from the list (1-2 per part, most specific first).
"keywords": 6-10 search terms a student might type for this part (synonyms, abbreviations, full names).
"summary": one plain sentence saying what the part tests (no answer).

Return ONLY a JSON object: {{"<part id>": {{"topics": ["1.2"], "keywords": [...], "summary": "..."}}, ...}}

QUESTION CONTEXT:
{stem}

PARTS:
{parts}
"""


def _topic_list() -> str:
    return "\n".join(f'{t["id"]}: {t["name"]}  [{t["section"]}]' for t in TOPICS)


def _load_cache() -> dict:
    return json.loads(config.TAG_CACHE.read_text()) if config.TAG_CACHE.exists() else {}


def llm_tag_question(leaves: list[dict], client, cache: dict) -> dict[str, dict]:
    """Tag all leaves of ONE question in a single call."""
    stem = (leaves[0].get("stem_text") or "")[:1200]
    parts = "\n\n".join(
        f'--- {l["qid"]} ({l["marks"]} marks)\nQUESTION: {l["text"][:900]}\nMARK SCHEME: {l.get("ms_text", "")[:700]}'
        for l in leaves)
    prompt = PROMPT.format(topics=_topic_list(), stem=stem or "(none)", parts=parts)
    h = hashlib.sha1((config.LLM_MODEL + prompt).encode()).hexdigest()
    if h in cache:
        raw = cache[h]
    else:
        resp = client.messages.create(model=config.LLM_MODEL, max_tokens=1500,
                                      messages=[{"role": "user", "content": prompt}])
        raw = "".join(b.text for b in resp.content if getattr(b, "text", None))
        cache[h] = raw
    raw = re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.M).strip()
    data = json.loads(raw)
    out = {}
    for l in leaves:
        d = data.get(l["qid"], {})
        ids = [i for i in d.get("topics", []) if i in TOPIC_BY_ID]
        out[l["qid"]] = dict(
            topics=[f'{i} {TOPIC_BY_ID[i]["name"]}' for i in ids],
            keywords=[str(k) for k in d.get("keywords", [])][:12],
            summary=str(d.get("summary", ""))[:300],
            tag_source="llm",
        )
    return out


def tag_records(records: list[dict], use_llm: bool = True) -> list[dict]:
    client, cache = None, {}
    if use_llm and os.getenv("ANTHROPIC_API_KEY"):
        try:
            import anthropic
            client = anthropic.Anthropic()
            cache = _load_cache()
        except ImportError:
            print("  [tagger] 'anthropic' not installed -> keyword tagging")
    elif use_llm:
        print("  [tagger] ANTHROPIC_API_KEY not set -> keyword tagging")

    by_q: dict[tuple, list[dict]] = {}
    for r in records:
        by_q.setdefault((r["paper_key"], r["question_no"]), []).append(r)

    for (_, _), leaves in by_q.items():
        tags = {}
        if client:
            try:
                tags = llm_tag_question(leaves, client, cache)
            except Exception as e:                       # network / JSON error -> fall back
                print(f"  [tagger] LLM failed for {leaves[0]['id']}: {e}")
        for l in leaves:
            t = tags.get(l["qid"]) or keyword_tag(l)
            # always merge in keyword hits so exact terms are searchable even if the LLM missed them
            if t["tag_source"] == "llm":
                kw = keyword_tag(l)["keywords"]
                t["keywords"] = list(dict.fromkeys(t["keywords"] + kw))
            l.update(t)
    if client:
        config.TAG_CACHE.write_text(json.dumps(cache))
    return records
