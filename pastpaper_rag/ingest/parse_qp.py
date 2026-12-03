"""Parse a Cambridge 9618 question paper into LEAF records (one per answerable part).

Layout facts this relies on (verified on 9618/11 O/N 2025):
  * question number sits alone at x~50, on the same baseline as the first sub-part label
  * level-1 labels (a)(b).. start at x~72, level-2 labels (i)(ii).. at x~90-95
  * every answerable part ends with a right-aligned marks box "[n]"
  * page furniture: barcodes (y<58), UCLES footer (y>786), 'DO NOT WRITE IN THIS MARGIN'
"""
from __future__ import annotations
import re
from dataclasses import dataclass, field
from pathlib import Path
import pymupdf

from .pdfutil import (Line, page_content, crop_png, HEADER_CUT, FOOTER_CUT)

LABEL_RE = re.compile(r"^\(([a-z]|[ivx]{1,4})\)\s*")
QNUM_RE = re.compile(r"^(\d{1,2})(?:\s+|$)")
TRAIL_MARKS_RE = re.compile(r"\s*\[(\d{1,2})\]\s*$")
Q_X_MAX = 62        # question numbers are left of this x
L1_X_MAX = 80       # (a) labels are left of this x, (i) labels right of it


@dataclass
class Block:
    qn: int
    path: list[str]                     # [] = question stem, ['a'], ['a','i']
    lines: list[Line] = field(default_factory=list)   # text lines (marks line excluded)
    marks: int | None = None
    marks_line: Line | None = None
    start: tuple[int, float] = (0, 0.0)

    @property
    def qid(self) -> str:
        return f"{self.qn}" + "".join(f"({p})" for p in self.path)

    @property
    def text(self) -> str:
        return "\n".join(l.text for l in self.lines).strip()


def _split_label_line(line: Line, is_qstart: bool):
    """Return (labels, remaining_text, level_of_first_label)."""
    text, labels = line.text, []
    while True:
        m = LABEL_RE.match(text)
        if not m:
            break
        labels.append(m.group(1))
        text = text[m.end():]
    if not labels:
        return [], line.text, 0
    first_level = 1 if (is_qstart or line.x0 < L1_X_MAX) else 2
    return labels, text.strip(), first_level


def collect_lines(doc: pymupdf.Document) -> list[Line]:
    lines: list[Line] = []
    for pn in range(1, len(doc)):                       # page 0 = cover
        if "BLANK PAGE" in doc[pn].get_text():          # also carries copyright boilerplate
            continue
        lines += page_content(doc[pn], pn)
    return lines


def build_blocks(lines: list[Line]) -> list[Block]:
    blocks: list[Block] = []
    cur: Block | None = None
    expected, path = 1, []

    for ln in lines:
        text = ln.text
        is_q = False
        if ln.kind == "text" and ln.x0 < Q_X_MAX:
            m = QNUM_RE.match(text)
            if m and int(m.group(1)) == expected:
                is_q = True
                expected += 1
                qn = int(m.group(1))
                text = text[m.end():]
                path = []
                cur = Block(qn, [], start=(ln.page, ln.y0))
                blocks.append(cur)
        if cur is None:
            continue

        if ln.kind == "text":
            tmp = Line(ln.page, ln.x0, ln.y0, ln.y1, text)
            labels, rest, lvl = _split_label_line(tmp, is_q)
            if labels:
                if lvl == 1:
                    path = list(labels[:2])
                else:
                    path = [path[0] if path else "?", labels[0]]
                    if len(labels) > 1:
                        path = path[:1] + labels[:2]
                cur = Block(cur.qn, list(path), start=(ln.page, ln.y0))
                blocks.append(cur)
                text = rest
            # trailing marks "[2]"
            mm = TRAIL_MARKS_RE.search(text)
            if mm:
                cur.marks = int(mm.group(1))
                cur.marks_line = Line(ln.page, ln.x0, ln.y0, ln.y1, mm.group(0).strip())
                text = text[:mm.start()].strip()
            if text:
                cur.lines.append(Line(ln.page, ln.x0, ln.y0, ln.y1, text))
        else:                                           # table markdown
            cur.lines.append(ln)
    return blocks


def _segments(blocks: list[Block], i: int):
    """(page, y0, y1) crop segments for block i."""
    b = blocks[i]
    pts = list(b.lines) + ([b.marks_line] if b.marks_line else [])
    if not pts:
        return []
    pages = sorted({l.page for l in pts})
    nxt = blocks[i + 1] if i + 1 < len(blocks) else None
    segs = []
    for p in pages:
        on_p = [l for l in pts if l.page == p]
        y0 = (b.start[1] - 3) if p == b.start[0] else HEADER_CUT
        if b.marks_line and b.marks_line.page == p:
            y1 = b.marks_line.y1 + 5
        elif nxt and nxt.start[0] == p:
            y1 = nxt.start[1] - 3
        elif p < pages[-1]:
            y1 = FOOTER_CUT - 4
        else:
            y1 = max(l.y1 for l in on_p) + 5
        segs.append((p, y0, y1))
    return segs


def to_leaves(blocks: list[Block]):
    """Collapse blocks into leaf records with inherited context."""
    leaves = []
    by_q: dict[int, list[int]] = {}
    for i, b in enumerate(blocks):
        by_q.setdefault(b.qn, []).append(i)

    for qn, idxs in by_q.items():
        qblocks = [blocks[i] for i in idxs]
        for k, i in enumerate(idxs):
            b = blocks[i]
            nxt_path = blocks[idxs[k + 1]].path if k + 1 < len(idxs) else None
            has_child = nxt_path is not None and len(nxt_path) > len(b.path) and nxt_path[:len(b.path)] == b.path
            has_labels = any(x.path for x in qblocks)
            is_leaf = (not has_child) and (b.path or not has_labels)
            if not is_leaf:
                continue
            # ancestors = earlier blocks of this question whose path is a proper prefix of ours
            ctx_idx = [j for j in idxs if j < i
                       and len(blocks[j].path) < len(b.path)
                       and blocks[j].path == b.path[:len(blocks[j].path)]]
            leaves.append(dict(
                qid=b.qid, question_no=qn, part="".join(f"({p})" for p in b.path),
                marks=b.marks, text=b.text,
                stem_text="\n".join(blocks[j].text for j in ctx_idx if blocks[j].text).strip(),
                _idx=i, _ctx=ctx_idx,
            ))
    return leaves


def parse_qp(pdf_path: Path, key: str, img_dir: Path, dpi: int = 130) -> list[dict]:
    doc = pymupdf.open(pdf_path)
    blocks = build_blocks(collect_lines(doc))
    leaves = to_leaves(blocks)
    qdir = img_dir / key
    qdir.mkdir(parents=True, exist_ok=True)

    def render(i: int, name: str) -> list[str]:
        out = []
        for n, (p, y0, y1) in enumerate(_segments(blocks, i)):
            f = qdir / f"{name}_p{p + 1}_{n}.png"
            if crop_png(doc, p, y0, y1, f, dpi, x0=40, x1=556):
                out.append(str(f.relative_to(img_dir.parent)))
        return out

    stem_cache: dict[int, list[str]] = {}
    for lf in leaves:
        safe = re.sub(r"[()]", "_", lf["qid"]).strip("_")
        lf["images"] = render(lf.pop("_idx"), f"qp_{safe}")
        imgs = []
        for j in lf.pop("_ctx"):
            if j not in stem_cache:
                stem_cache[j] = render(j, f"qpstem_{blocks[j].qid.replace('(', '_').replace(')', '')}")
            imgs += stem_cache[j]
        lf["stem_images"] = imgs
        lf["pages"] = sorted({int(re.search(r"_p(\d+)_", im).group(1)) for im in lf["images"]})
    return leaves
