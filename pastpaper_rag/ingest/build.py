"""Ingest every QP/MS pair in PDF_DIR -> data/out/records.jsonl (one JSON record per answerable part)."""
from __future__ import annotations
import json
import re
import shutil
import sys

import config
from .meta import discover, PaperKey
from .parse_qp import parse_qp
from .parse_ms import parse_ms
from .tagger import tag_records


def resolve_ms(qid: str, ms: dict[str, dict]):
    """Join key fallback: exact id -> children (MS split finer) -> parent (MS grouped coarser)."""
    if qid in ms:
        return ms[qid], "exact"
    kids = [v for k, v in ms.items() if k.startswith(qid + "(")]
    if kids:
        merged = dict(kids[0])
        merged["ms_text"] = "\n".join(f'[{k["qid"]}] {k["ms_text"]}' for k in kids)
        merged["ms_images"] = [i for k in kids for i in k["ms_images"]]
        merged["marks"] = sum(k["marks"] or 0 for k in kids)
        return merged, "children"
    parent = qid
    while True:                                   # 7(d)(ii) -> 7(d) -> 7
        shorter = re.sub(r"\([a-z]+\)$", "", parent)
        if shorter == parent:
            break
        parent = shorter
        if parent in ms:
            return ms[parent], "parent"
    return None, "missing"


def ingest_pair(key: PaperKey, files: dict, report: dict) -> list[dict]:
    qp = parse_qp(files["qp"], key.key, config.IMG_DIR, config.IMG_DPI)
    ms = parse_ms(files["ms"], key.key, config.IMG_DIR, config.IMG_DPI)

    issues = []
    qp_ids = [l["qid"] for l in qp]
    qp_total = sum(l["marks"] or 0 for l in qp)
    ms_total = sum(m["marks"] or 0 for m in ms.values())
    if qp_total != ms_total:
        issues.append(f"total marks QP={qp_total} vs MS={ms_total}")
    miss_q = [q for q in qp_ids if q not in ms]
    miss_m = [q for q in ms if q not in qp_ids]
    if miss_q: issues.append(f"in QP but not MS: {miss_q}")
    if miss_m: issues.append(f"in MS but not QP: {miss_m}")
    no_marks = [l["qid"] for l in qp if l["marks"] is None]
    if no_marks: issues.append(f"QP parts with no [marks] box: {no_marks}")
    nums = sorted({l["question_no"] for l in qp})
    if nums != list(range(1, nums[-1] + 1)):
        issues.append(f"question numbers not contiguous: {nums}")

    recs = []
    meta = key.meta()
    for l in qp:
        m, how = resolve_ms(l["qid"], ms)
        if m and m["marks"] is not None and l["marks"] is not None and m["marks"] != l["marks"]:
            issues.append(f'marks differ at {l["qid"]}: QP={l["marks"]} MS={m["marks"]}')
        recs.append(dict(
            id=f'{key.key}_{l["qid"]}', paper_key=key.key, **{k: meta[k] for k in
                ("subject", "session", "session_name", "year", "paper", "variant", "label")},
            qid=l["qid"], question_no=l["question_no"], part=l["part"],
            marks=l["marks"] if l["marks"] is not None else (m or {}).get("marks"),
            text=l["text"], stem_text=l["stem_text"],
            ms_text=(m or {}).get("ms_text", ""), ms_join=how,
            images=l["images"], stem_images=l["stem_images"],
            ms_images=(m or {}).get("ms_images", []),
            pages=l["pages"], source_qp=files["qp"].name, source_ms=files["ms"].name,
        ))
    report[key.key] = dict(parts=len(recs), qp_marks=qp_total, ms_marks=ms_total,
                           ok=not issues, issues=issues)
    return recs


def run(use_llm: bool = True, clean: bool = True):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if clean and config.IMG_DIR.exists():
        shutil.rmtree(config.IMG_DIR)
    config.OUT_DIR.mkdir(parents=True, exist_ok=True)
    pairs = discover(config.PDF_DIR)
    min_year = config.INGEST_MIN_YEAR
    records, report = [], {}
    print(f"[ingest] subject={config.SUBJECT} ({config.SUBJECT_CODE}) pdf_dir={config.PDF_DIR}"
          + (f" min_year={min_year}" if min_year else ""))
    for key, files in sorted(pairs.items(), key=lambda kv: kv[0].key):
        if min_year and key.year < min_year:
            continue
        if "qp" not in files or "ms" not in files:
            report[key.key] = dict(ok=False, issues=[f"unpaired file(s): {sorted(files)}"])
            print(f"[skip] {key.key}: missing {'ms' if 'qp' in files else 'qp'}")
            continue
        print(f"[parse] {key.label}")
        try:
            records += ingest_pair(key, files, report)
        except Exception as e:                    # one bad PDF must not stop the batch
            report[key.key] = dict(ok=False, issues=[f"parser crashed: {e!r}"])
            print(f"  [error] {e!r}")
    print(f"[tag] {len(records)} parts")
    records = tag_records(records, use_llm=use_llm)
    with open(config.RECORDS, "w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    (config.OUT_DIR / "validation.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    bad = {k: v for k, v in report.items() if not v["ok"]}
    print(f"[done] {len(records)} records from {len(report)} papers; {len(bad)} with issues")
    for k, v in bad.items():
        print(f"  ! {k}: {v['issues']}")
    return records
