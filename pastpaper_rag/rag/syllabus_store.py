"""Load ingested syllabus outcomes / versions for generation and topic resolution."""
from __future__ import annotations
import json
from functools import lru_cache

import config


@lru_cache(maxsize=1)
def load_versions() -> dict:
    if not config.SYLLABUS_VERSIONS.exists():
        return {}
    return json.loads(config.SYLLABUS_VERSIONS.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def load_outcomes() -> list[dict]:
    if not config.SYLLABUS_OUTCOMES.exists():
        return []
    rows = []
    with open(config.SYLLABUS_OUTCOMES, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def clear_cache():
    load_versions.cache_clear()
    load_outcomes.cache_clear()


def active_syllabus_id(override: str | None = None) -> str | None:
    if override:
        return override
    if config.ACTIVE_SYLLABUS:
        return config.ACTIVE_SYLLABUS
    reg = load_versions()
    return reg.get("active_syllabus")


def topic_status(topic_id: str, syllabus_id: str | None = None) -> dict:
    reg = load_versions()
    return (reg.get("topic_status") or {}).get(topic_id, dict(status="stable", depth_note=""))


def syllabus_for_year(year: int) -> str | None:
    reg = load_versions()
    ym = reg.get("year_map") or {}
    return ym.get(str(year))


def outcomes_for_topics(topic_ids: list[str], syllabus_id: str | None = None,
                        limit: int = 20) -> list[dict]:
    sid = active_syllabus_id(syllabus_id)
    if not sid:
        return []
    want = set(topic_ids)
    rows = [r for r in load_outcomes()
            if r["syllabus_id"] == sid and r["topic_id"] in want]
    return rows[:limit]


def format_outcomes_block(rows: list[dict]) -> str:
    if not rows:
        return "(no syllabus outcomes loaded — run: python cli.py syllabus)"
    by: dict[str, list[str]] = {}
    names = {}
    for r in rows:
        by.setdefault(r["topic_id"], []).append(r["outcome"])
        names[r["topic_id"]] = r.get("name") or r["topic_id"]
    parts = []
    for tid in sorted(by, key=lambda x: [int(p) for p in x.split(".")]):
        parts.append(f"{tid} {names[tid]}:")
        for o in by[tid][:8]:
            parts.append(f"  - {o}")
    return "\n".join(parts)


def paper_compatible_with_active(year: int, topic_ids: list[str],
                                 syllabus_id: str | None = None) -> str:
    """How to treat a past paper for generation under the active syllabus.

    Returns: 'full' | 'style_only' | 'skip'
    """
    sid = active_syllabus_id(syllabus_id)
    if not sid:
        return "full"
    paper_sid = syllabus_for_year(year)
    statuses = [topic_status(t, sid).get("status", "stable") for t in topic_ids] or ["stable"]
    if any(s == "removed" for s in statuses):
        return "skip"
    if all(s == "stable" for s in statuses):
        return "full"
    if any(s == "new" for s in statuses):
        # new topics: old papers are style neighbours only (or skip if same id can't exist)
        return "style_only"
    if any(s == "depth_changed" for s in statuses):
        # prefer same-window papers as full; older = style only
        if paper_sid == sid:
            return "full"
        return "style_only"
    return "full" if paper_sid == sid else "style_only"
