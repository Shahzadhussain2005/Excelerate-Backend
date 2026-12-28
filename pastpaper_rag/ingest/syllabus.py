"""Parse Cambridge *_SY.pdf syllabi into versioned topic outcomes (9618 / 9702).

Writes under the active subject OUT_DIR:
  syllabus_outcomes.jsonl, syllabus_versions.json, syllabus_topics.json
"""
from __future__ import annotations
import json
import re
from collections import defaultdict
from pathlib import Path

import pymupdf

import config

# Cambridge subject-content topic ids look like 1.1, 8.3, 13.2
# Newer PDFs often split: "1.1\t" then "Data Representation" on the next line.
TOPIC_HDR_RE = re.compile(
    r"^(?P<id>\d{1,2}\.\d{1,2})\s+(?P<name>[A-Z][^\n]{2,90}?)(?:\s+continued)?\s*$"
)
TOPIC_ID_ONLY_RE = re.compile(r"^(?P<id>\d{1,2}\.\d{1,2})\s*$")
TOPIC_NAME_RE = re.compile(r"^(?P<name>[A-Z][A-Za-z0-9][^\n]{1,90}?)(?:\s+continued)?\s*$")
SECTION_HDR_RE = re.compile(
    r"^(?P<num>\d{1,2})\s+(?P<name>[A-Z][A-Za-z][^\n]{2,80}?)\s*$"
)
# Word boundaries matter: "Constructs" / "User-defined" must NOT match Construct/Use.
# Physics lists numbered outcomes: "1  understand that..." / "2  recall ..."
OUTCOME_START_RE = re.compile(
    r"^(?:\d{1,2}\s+)?"
    r"(?:Show understanding|Candidates should|Demonstrate|Explain|Describe|"
    r"Identify|Discuss|Write|Use|Apply|Construct|Perform|Produce|Compare|"
    r"Evaluate|State|Recall|Know|Be able to|Recognise|Recognize|Understand|"
    r"Define|Derive|Sketch|Calculate|Determine|Analyse|Analyze|Solve|Draw|"
    r"Make|Express|Distinguish|Relate|Appreciate)\b",
    re.I,
)
JUNK_LINE_RE = re.compile(
    r"^(?:www\.cambridge|Back to contents|Notes and guidance|Subject content|"
    r"Cambridge International|Page \d+|^\d+$|For examination|Version \d|"
    r"AS Level subject content|A Level subject content)",
    re.I,
)
FOOTER_RE = re.compile(
    r"Cambridge International AS & A Level (?:Computer Science|Physics) \d{4} syllabus.*",
    re.I,
)


def discover_syllabus_pdfs(root: Path | None = None) -> list[dict]:
    """Find *_SY.pdf / *_sy.pdf under SYLLABUS_DIR; derive syllabus_id from folder/name."""
    root = root or config.SYLLABUS_DIR
    code = config.SUBJECT_CODE
    found = []
    pdfs = list(root.rglob("*_SY.pdf")) + list(root.rglob("*_sy.pdf"))
    # unique paths; skip archive/hidden folders (e.g. _old_2022-2024)
    seen_path, pdfs_u = set(), []
    for p in pdfs:
        if any(part.startswith(("_", ".")) for part in p.relative_to(root).parts):
            continue
        if p.resolve() in seen_path:
            continue
        seen_path.add(p.resolve())
        pdfs_u.append(p)
    for p in sorted(pdfs_u):
        folder = p.parent.name
        m = re.match(r"^(\d{4})(?:-(\d{4}))?$", folder)
        if m:
            y0 = int(m.group(1))
            y1 = int(m.group(2) or m.group(1))
        else:
            # 9702_y15_sy / 9702_2022-2024_SY / 9618_2026_SY
            m = re.search(r"(?:y|_)(\d{2})(?:_sy)?$", p.stem, re.I)
            m2 = re.search(r"(\d{4})(?:-(\d{4}))?", p.stem)
            if m2 and len(m2.group(1)) == 4 and int(m2.group(1)) > 1990:
                y0 = int(m2.group(1))
                y1 = int(m2.group(2) or m2.group(1))
            elif m:
                y0 = y1 = 2000 + int(m.group(1))
            else:
                continue
        sid = f"{code}_{y0}-{y1}" if y0 != y1 else f"{code}_{y0}"
        found.append(dict(
            syllabus_id=sid,
            year_from=y0,
            year_to=y1,
            path=p,
            label=folder,
        ))
    seen, out = set(), []
    for f in found:
        if f["syllabus_id"] in seen:
            continue
        seen.add(f["syllabus_id"])
        out.append(f)
    return out


def _clean_line(s: str) -> str:
    s = s.replace("\u2002", " ").replace("\u00a0", " ").replace("\ufeff", "")
    s = FOOTER_RE.sub("", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _pdf_text(path: Path) -> str:
    doc = pymupdf.open(path)
    parts = []
    for page in doc:
        parts.append(page.get_text("text"))
    return "\n".join(parts)


def _subject_content_slice(text: str) -> str:
    """Keep the Subject content chapter; drop front/back matter when possible."""
    # Prefer the second occurrence (body) over TOC
    matches = list(re.finditer(r"(?im)^3\s+Subject content\b|^Subject content\b", text))
    if len(matches) >= 2:
        start = matches[1].start()
    elif matches:
        start = matches[0].start()
    else:
        start = 0
    end_m = re.search(
        r"(?im)^4\s+Details of the assessment\b|^5\s+What else you need to know\b|"
        r"^Changes to this syllabus\b|^Making entries\b",
        text[start + 20:],
    )
    end = start + 20 + end_m.start() if end_m else len(text)
    return text[start:end]


def _papers_for_topic(tid: str) -> list[int]:
    sec_num = int(tid.split(".")[0])
    info = config.SUBJECT_INFO
    as_secs = info.get("as_sections") or set()
    al_secs = info.get("alevel_sections") or set()
    papers = []
    if config.SUBJECT == "physics":
        if sec_num in as_secs:
            papers += [1, 2, 3]
        if sec_num in al_secs:
            papers += [4, 5]
    else:
        if sec_num in as_secs:
            papers += [1, 2] if sec_num >= 9 else [1]
        if sec_num in al_secs:
            papers += [3] if sec_num < 19 else [3, 4]
    return sorted(set(papers))


def _ensure_topic(topics: dict, tid: str, name: str, section_name: str,
                  syllabus_id: str, year_from: int, year_to: int, source: str) -> None:
    name = re.sub(r"\s+continued$", "", name.strip(), flags=re.I)
    if tid not in topics:
        topics[tid] = dict(
            topic_id=tid,
            name=name,
            section=section_name or tid.split(".")[0],
            syllabus_id=syllabus_id,
            year_from=year_from,
            year_to=year_to,
            papers=_papers_for_topic(tid),
            outcomes=[],
            source=source,
        )
    elif len(name) > len(topics[tid]["name"]):
        topics[tid]["name"] = name


def parse_syllabus_pdf(path: Path, syllabus_id: str, year_from: int, year_to: int) -> list[dict]:
    """Return topic records with outcomes for one syllabus PDF."""
    raw = _pdf_text(path)
    body = _subject_content_slice(raw)
    lines = [_clean_line(ln) for ln in body.splitlines()]
    lines = [ln for ln in lines if ln and not JUNK_LINE_RE.match(ln) and len(ln) > 1]

    topics: dict[str, dict] = {}
    section_name = ""
    current_id = None
    pending_id = None  # id-only line waiting for name on next line
    buf: list[str] = []

    def flush():
        nonlocal buf, current_id
        if not current_id or current_id not in topics:
            buf = []
            return
        outcomes = []
        cur = ""
        for piece in buf:
            if OUTCOME_START_RE.match(piece) or piece.startswith("•") or piece.startswith("-"):
                if cur:
                    outcomes.append(cur.strip(" •-"))
                cur = piece.lstrip(" •-")
            elif cur:
                cur = cur + " " + piece
            else:
                if len(piece) > 40 and not piece.lower().startswith("notes"):
                    outcomes.append(piece)
        if cur:
            outcomes.append(cur.strip(" •-"))
        seen = set()
        clean = []
        for o in outcomes:
            o = re.sub(r"\s+", " ", o).strip()
            if len(o) < 12:
                continue
            key = o.lower()
            if key in seen:
                continue
            seen.add(key)
            clean.append(o)
        topics[current_id]["outcomes"] = clean
        buf = []

    i = 0
    while i < len(lines):
        ln = lines[i]
        if ln.lower() in ("candidates should be able to:", "notes and guidance"):
            i += 1
            continue

        # Resolve pending id + next-line name (2026+ layout)
        if pending_id:
            nm = TOPIC_NAME_RE.match(ln)
            # Prefer treating the next title-like line as the topic name even if a
            # verb prefix overlaps (handled by OUTCOME_START_RE word boundaries).
            if nm and not OUTCOME_START_RE.match(ln):
                flush()
                _ensure_topic(topics, pending_id, nm.group("name"), section_name,
                              syllabus_id, year_from, year_to, path.name)
                current_id = pending_id
                pending_id = None
                i += 1
                continue
            # not a name — drop pending and reprocess this line
            pending_id = None

        sm = SECTION_HDR_RE.match(ln)
        if sm and "." not in sm.group("num") and int(sm.group("num")) <= 20:
            name = sm.group("name").strip()
            if len(name) < 60 and not OUTCOME_START_RE.match(name):
                section_name = f'{sm.group("num")} {name}'
                i += 1
                continue

        tm = TOPIC_HDR_RE.match(ln)
        if tm:
            flush()
            _ensure_topic(topics, tm.group("id"), tm.group("name"), section_name,
                          syllabus_id, year_from, year_to, path.name)
            current_id = tm.group("id")
            i += 1
            continue

        id_only = TOPIC_ID_ONLY_RE.match(ln)
        if id_only:
            pending_id = id_only.group("id")
            i += 1
            continue

        if current_id:
            buf.append(ln)
        i += 1
    flush()
    return [topics[k] for k in sorted(topics, key=lambda x: [int(p) for p in x.split(".")])]


def _tokenize_set(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]{3,}", text.lower()))


def _outcome_blob(topic: dict) -> str:
    return " ".join(topic.get("outcomes") or [])


def diff_topics(current: list[dict], previous: list[dict] | None) -> dict[str, dict]:
    """Return topic_id -> {status, depth_note} for active topics (+ removed from previous)."""
    cur = {t["topic_id"]: t for t in current}
    prev = {t["topic_id"]: t for t in (previous or [])}
    status: dict[str, dict] = {}
    for tid, t in cur.items():
        if tid not in prev:
            status[tid] = dict(status="new", depth_note="Only in active syllabus")
            continue
        a = _tokenize_set(_outcome_blob(t))
        b = _tokenize_set(_outcome_blob(prev[tid]))
        if not a and not b:
            status[tid] = dict(status="stable", depth_note="")
            continue
        inter = len(a & b)
        union = len(a | b) or 1
        j = inter / union
        ratio = (len(a) + 1) / (len(b) + 1)
        if j >= 0.72 and 0.7 <= ratio <= 1.4:
            status[tid] = dict(status="stable", depth_note="")
        else:
            note = "Outcomes changed vs previous syllabus"
            if ratio > 1.35:
                note = "Topic depth increased vs previous syllabus"
            elif ratio < 0.75:
                note = "Topic depth reduced vs previous syllabus"
            status[tid] = dict(status="depth_changed", depth_note=note)
    for tid in prev:
        if tid not in cur:
            status[tid] = dict(status="removed", depth_note="Present in previous syllabus only")
    return status


def keywords_from_topic(topic: dict, max_kw: int = 14) -> list[str]:
    """Build search keywords from topic name + outcome phrases."""
    stop = {
        "the", "and", "for", "with", "from", "that", "this", "into", "using", "used",
        "show", "understanding", "able", "should", "candidates", "including", "how",
        "what", "when", "their", "them", "than", "also", "such", "each", "between",
        "about", "other", "more", "can", "may", "will", "been", "being", "have",
        "need", "needs", "purpose", "example", "examples", "differences", "different",
    }
    kws = []
    # name tokens / phrases
    name = topic["name"]
    kws.append(name.lower())
    for w in re.findall(r"[A-Za-z][A-Za-z0-9\-/]{2,}", name):
        if w.lower() not in stop:
            kws.append(w)
    # pull multi-word technical phrases from outcomes (quoted or Capitalised runs skipped)
    blob = _outcome_blob(topic)
    for phrase in re.findall(
        r"\b(?:primary key|foreign key|truth table|operating system|assembly language|"
        r"two'?s complement|floating[- ]point|packet switching|circuit switching|"
        r"normalisation|relational database|logic gate|fetch[- ]execute|"
        r"data integrity|machine learning|artificial intelligence|linked list|"
        r"binary search|bubble sort|abstract data type)\b",
        blob, re.I,
    ):
        kws.append(phrase)
    # frequent content words
    counts: dict[str, int] = defaultdict(int)
    for w in re.findall(r"[a-z][a-z0-9\-]{3,}", blob.lower()):
        if w in stop:
            continue
        counts[w] += 1
    for w, _ in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:8]:
        kws.append(w)
    # unique preserve order
    out, seen = [], set()
    for k in kws:
        k = k.strip().lower()
        if not k or k in seen or len(k) < 3:
            continue
        seen.add(k)
        out.append(k)
        if len(out) >= max_kw:
            break
    return out


def build_topics_json(topics: list[dict], status_map: dict[str, dict],
                      syllabus_id: str) -> dict:
    rows = []
    for t in topics:
        st = status_map.get(t["topic_id"], {})
        if st.get("status") == "removed":
            continue
        rows.append(dict(
            id=t["topic_id"],
            section=t.get("section") or t["topic_id"].split(".")[0],
            name=t["name"],
            keywords=keywords_from_topic(t),
            syllabus_id=syllabus_id,
            status=st.get("status", "stable"),
            depth_note=st.get("depth_note", ""),
            papers=t.get("papers") or [],
            outcomes=t.get("outcomes") or [],
        ))
    return {
        "_note": f"Generated from {syllabus_id}. Outcomes drive generation; keywords drive search/tagging.",
        "active_syllabus": syllabus_id,
        "topics": rows,
    }


def year_to_syllabus_id(year: int, versions: list[dict]) -> str | None:
    for v in versions:
        if v["year_from"] <= year <= v["year_to"]:
            return v["syllabus_id"]
    return None


def run(active: str | None = None, write_topics: bool = True) -> dict:
    """Ingest all *_SY.pdf files, diff vs previous, write artefacts. Returns summary."""
    config.OUT_DIR.mkdir(parents=True, exist_ok=True)
    versions = discover_syllabus_pdfs()
    if not versions:
        raise FileNotFoundError(f"No *_SY.pdf under {config.SYLLABUS_DIR}")

    by_id: dict[str, list[dict]] = {}
    all_outcomes: list[dict] = []
    for v in versions:
        print(f"[syllabus] parse {v['syllabus_id']} <- {v['path'].name}")
        topics = parse_syllabus_pdf(v["path"], v["syllabus_id"], v["year_from"], v["year_to"])
        by_id[v["syllabus_id"]] = topics
        for t in topics:
            for i, o in enumerate(t.get("outcomes") or []):
                all_outcomes.append(dict(
                    syllabus_id=v["syllabus_id"],
                    topic_id=t["topic_id"],
                    name=t["name"],
                    section=t.get("section"),
                    outcome=o,
                    outcome_i=i,
                    year_from=v["year_from"],
                    year_to=v["year_to"],
                    papers=t.get("papers") or [],
                    source=t.get("source"),
                ))
        print(f"  topics={len(topics)} outcomes={sum(len(t.get('outcomes') or []) for t in topics)}")

    # active = latest by year_to unless specified
    versions_sorted = sorted(versions, key=lambda v: (v["year_to"], v["year_from"]))
    if active:
        if active not in by_id:
            # allow bare year folder label
            match = next((v for v in versions if active in (v["syllabus_id"], v["label"], str(v["year_to"]))), None)
            if not match:
                raise ValueError(f"Unknown syllabus {active!r}; have {[v['syllabus_id'] for v in versions]}")
            active_id = match["syllabus_id"]
        else:
            active_id = active
    else:
        active_id = versions_sorted[-1]["syllabus_id"]

    # previous = prior version in sorted list
    ids_sorted = [v["syllabus_id"] for v in versions_sorted]
    prev_id = None
    if active_id in ids_sorted:
        i = ids_sorted.index(active_id)
        if i > 0:
            prev_id = ids_sorted[i - 1]

    status_map = diff_topics(by_id[active_id], by_id.get(prev_id) if prev_id else None)

    # write outcomes jsonl
    with open(config.SYLLABUS_OUTCOMES, "w", encoding="utf-8") as f:
        for row in all_outcomes:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    registry = dict(
        active_syllabus=active_id,
        previous_syllabus=prev_id,
        versions=[{
            "syllabus_id": v["syllabus_id"],
            "year_from": v["year_from"],
            "year_to": v["year_to"],
            "label": v["label"],
            "path": str(v["path"].relative_to(config.ROOT)),
            "topic_count": len(by_id[v["syllabus_id"]]),
        } for v in versions_sorted],
        topic_status={tid: st for tid, st in status_map.items()
                      if st.get("status") != "removed" or tid in {t["topic_id"] for t in by_id[active_id]}},
        # keep removed list separately for reference
        removed=[tid for tid, st in status_map.items() if st.get("status") == "removed"],
        year_map={str(y): year_to_syllabus_id(y, versions_sorted)
                  for y in range(min(v["year_from"] for v in versions_sorted),
                                 max(v["year_to"] for v in versions_sorted) + 1)},
    )
    # attach status onto full map including removed
    registry["topic_status"] = status_map
    config.SYLLABUS_VERSIONS.write_text(json.dumps(registry, indent=2), encoding="utf-8")

    topics_doc = build_topics_json(by_id[active_id], status_map, active_id)
    if write_topics:
        config.SYLLABUS_TOPICS.parent.mkdir(parents=True, exist_ok=True)
        config.SYLLABUS_TOPICS.write_text(
            json.dumps(topics_doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    counts = defaultdict(int)
    for st in status_map.values():
        counts[st["status"]] += 1
    summary = dict(
        subject=config.SUBJECT,
        code=config.SUBJECT_CODE,
        active=active_id,
        previous=prev_id,
        versions=len(versions),
        topics=len(by_id[active_id]),
        outcomes=sum(1 for r in all_outcomes if r["syllabus_id"] == active_id),
        status=dict(counts),
        topics_path=str(config.SYLLABUS_TOPICS),
    )
    print(f"[syllabus] subject={config.SUBJECT} active={active_id} previous={prev_id} status={dict(counts)}")
    print(f"[syllabus] wrote {config.SYLLABUS_OUTCOMES}, {config.SYLLABUS_VERSIONS}, {config.SYLLABUS_TOPICS}")
    return summary
