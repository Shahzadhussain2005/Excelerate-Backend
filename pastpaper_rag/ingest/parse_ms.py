"""Parse a Cambridge mark scheme into {question_id: record}.

Layouts this accepts:
  * portrait Question | Answer | Marks (9618/11)
  * the same table stored with a 90-degree page rotation (many Paper 3/4 schemes)
  * landscape Question | Answer | Marks | Guidance (2026, and some 2025 Paper 3s)
Column edges come from the header row, not from a fixed portrait x.
"""
from __future__ import annotations
import re
from pathlib import Path
import pymupdf

from .pdfutil import page_content, crop_png, clean_cell

ID_RE = re.compile(r"^\d{1,2}(\([a-z]+\))*$")
HEADER_WORDS = ("question", "answer", "marks", "guidance")
# Physics mark schemes use one code per mark (C1/A1/B1/M1); CS uses plain totals.
MARK_CODE_RE = re.compile(r"(?<![A-Za-z0-9])[A-Z]{1,3}\d{1,2}(?![A-Za-z0-9])")


def _upright(page):
    if page.rotation:
        page.remove_rotation()


def _header_xs(page) -> dict[str, float] | None:
    """x of Question / Answer / Marks (and Guidance) when they share a header line."""
    hits = []
    for w in page.get_text("words"):
        t = w[4].strip().lower()
        if t in HEADER_WORDS:
            hits.append((w[1], t, w[0]))
    hits.sort()
    bands: list[list] = []
    for y, t, x in hits:
        if bands and abs(y - bands[-1][0][0]) <= 8:
            bands[-1].append((y, t, x))
        else:
            bands.append([(y, t, x)])
    for band in bands:
        by = {t: x for _, t, x in band}
        if {"question", "answer", "marks"} <= by.keys() and by["question"] < by["answer"] < by["marks"]:
            return by
    return None


def _covers(cell, x: float) -> bool:
    return cell[0] - 4 <= x <= cell[2] + 4


def _col_bounds(page, tbl, header: dict[str, float] | None):
    """(question, answer, marks) x-ranges. Header-aligned 3- or 4-column row wins."""
    if header:
        for r in tbl.rows:
            cells = [c for c in r.cells if c]
            if len(cells) not in (3, 4):
                continue
            if cells[-1][2] - cells[0][0] < 400 or cells[0][2] - cells[0][0] > 120:
                continue
            if (_covers(cells[0], header["question"])
                    and _covers(cells[1], header["answer"])
                    and _covers(cells[2], header["marks"])):
                q, a, m = cells[0], cells[1], cells[2]
                return (q[0], q[2]), (a[0], a[2]), (m[0], m[2])
        # The question column sits left of the detected grid, or was merged into the answer.
        qx0 = header["question"] - 16
        qx1 = header["question"] + 78
        mark_cells = [c for r in tbl.rows for c in r.cells
                      if c and _covers(c, header["marks"]) and (c[2] - c[0]) < 90]
        if mark_cells:
            m = min(mark_cells, key=lambda c: c[2] - c[0])
            return (qx0, qx1), (qx1, m[0]), (m[0], m[2])
    for r in tbl.rows:
        cells = [c for c in r.cells if c]
        if len(cells) == 3 and cells[-1][2] - cells[0][0] > 400:
            return tuple((c[0], c[2]) for c in cells)
    return (49, 109), (109, 501), (501, 546)


def _qid_of(raw: str) -> str:
    """Question id, even when the cell also caught the first letters of the answer."""
    raw = clean_cell(raw).replace(" ", "")
    m = re.match(r"^(\d{1,2}(?:\([a-z]+\))+)", raw)
    if m:
        return m.group(1)
    m = re.match(r"^(\d{1,2})(?!\d)", raw)
    if m and int(m.group(1)) <= 20:
        rest = raw[m.end():]
        if not rest or rest[0].isalpha():
            return m.group(1)
    return raw


def _parse_marks(txt: str):
    txt = clean_cell(txt)
    if not txt:
        return None
    # Physics: "C1 A1 B1" is three marks, one per award code.
    codes = MARK_CODE_RE.findall(txt)
    if codes:
        return len(codes)
    if txt.isdigit() and len(txt) <= 2:
        return int(txt)
    nums = re.findall(r"(?<!\d)\d{1,2}(?!\d)", txt)
    if len(nums) == 1 and int(nums[0]) <= 20:
        return int(nums[0])
    return None


def _answer_tables(page):
    """Every wide table on the page, top to bottom. A page often splits the scheme in two."""
    tables = page.find_tables().tables
    wide = [t for t in tables if (t.bbox[2] - t.bbox[0]) > 400]
    wide.sort(key=lambda t: (t.bbox[1], t.bbox[0]))
    return wide, tables


def parse_ms(pdf_path: Path, key: str, img_dir: Path, dpi: int = 130) -> dict[str, dict]:
    doc = pymupdf.open(pdf_path)
    qdir = img_dir / key
    qdir.mkdir(parents=True, exist_ok=True)
    recs: dict[str, dict] = {}
    last: str | None = None

    for pn in range(len(doc)):
        page = doc[pn]
        _upright(page)
        header = _header_xs(page)
        tables, all_tables = _answer_tables(page)
        if not tables:
            continue
        seen_rows: set[tuple[int, int]] = set()
        for tbl in tables:
            inner = [t for t in all_tables if t is not tbl and (t.bbox[2] - t.bbox[0]) <= 400]
            (qx0, qx1), (ax0, ax1), (mx0, mx1) = _col_bounds(page, tbl, header)
            for row in tbl.rows:
                cells = [c for c in row.cells if c]
                if not cells:
                    continue
                y0 = min(c[1] for c in cells)
                y1 = max(c[3] for c in cells)
                if y1 - y0 < 8:
                    continue
                key_y = (round(y0), round(y1))
                if key_y in seen_rows:
                    continue
                seen_rows.add(key_y)
                qid = _qid_of(page.get_textbox(pymupdf.Rect(qx0, y0, qx1, y1)))
                if qid.lower() in ("question", "answer", "marks", "guidance"):
                    continue
                clip = pymupdf.Rect(ax0, y0, ax1, y1)
                in_row = [t for t in inner if ax0 - 2 <= t.bbox[0] and t.bbox[2] <= ax1 + 2
                          and y0 - 2 <= t.bbox[1] and t.bbox[3] <= y1 + 2]
                lines = page_content(page, pn, tables=in_row, clip=clip, header_cut=0, footer_cut=2000)
                text = "\n".join(l.text for l in lines).strip()
                marks = _parse_marks(page.get_textbox(pymupdf.Rect(mx0, y0, mx1, y1)))

                if ID_RE.match(qid):
                    if qid in recs:
                        prev = recs[qid]
                        if text and text not in prev["ms_text"]:
                            prev["ms_text"] = (prev["ms_text"] + "\n" + text).strip()
                        if marks is not None and prev["marks"] is None:
                            prev["marks"] = marks
                        last = qid
                        continue
                    safe = re.sub(r"[()]", "_", qid).strip("_")
                    img = qdir / f"ms_{safe}_p{pn + 1}.png"
                    ok = crop_png(doc, pn, y0, y1, img, dpi, x0=qx0, x1=mx1)
                    recs[qid] = dict(qid=qid, ms_text=text, marks=marks, page=pn + 1,
                                     ms_images=[str(img.relative_to(img_dir.parent))] if ok else [])
                    last = qid
                elif not qid and last and (text or marks is not None):
                    if text and text not in recs[last]["ms_text"]:
                        recs[last]["ms_text"] += "\n" + text
                    # Continuation rows repeat the award codes already counted on
                    # the question row; only fill the total when it is still empty.
                    if marks is not None and recs[last]["marks"] is None:
                        recs[last]["marks"] = marks
    return recs
