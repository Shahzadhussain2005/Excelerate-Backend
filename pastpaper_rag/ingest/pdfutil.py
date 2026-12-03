"""Shared PDF helpers for Cambridge past-paper parsing (PyMuPDF)."""
from __future__ import annotations
import re
from dataclasses import dataclass
from pathlib import Path
import pymupdf

pymupdf.TOOLS.mupdf_display_errors(False)

HEADER_CUT = 58      # anything above this y is barcode / page number
FOOTER_CUT = 793     # lines starting below this y are UCLES footer / barcode

JUNK_RE = re.compile(
    r"^(DO NOT WRITE IN THIS MARGIN\s*)+$"
    r"|^\*\s?\d{6,}\s?\*$"
    r"|^DFD$"
    r"|©.*(UCLES|Cambridge).*"
    r"|^(?:9618|9702)/\d+/[A-Z]/[A-Z]/\d+$"
    r"|^\[?Turn over\]?$"
    r"|^BLANK PAGE$"
    r"|^[,\s]*$"
)
DOTS_RE = re.compile(r"\.{4,}")
MARKS_RE = re.compile(r"^\[(\d{1,2})\]$")
# Some QP pages (notably 9618 O/N 2025) make find_tables() merge the barcode,
# margin text and the first question into one full-page "table". Those are not
# real tables; treating them as tables hides the question number and labels.
TABLE_JUNK_RE = re.compile(r"\*\s?\d{6,}\s?\*|DO NOT WRITE IN THIS MARGIN|\bDFD\b")


def junk_table(table) -> bool:
    try:
        cells = [clean_cell(c) for row in table.extract() for c in row if c]
    except Exception:
        return False
    return bool(TABLE_JUNK_RE.search(" ".join(cells)))


@dataclass
class Line:
    page: int          # 0-based
    x0: float
    y0: float
    y1: float
    text: str
    kind: str = "text"  # text | table


def _garbage(text: str) -> bool:
    """Barcode font renders as Latin-Extended junk (Ĭ Č ĥ ...)."""
    if not text:
        return False
    odd = sum(1 for c in text if ord(c) > 0x17F or ord(c) < 9)
    return odd / len(text) > 0.3


def raw_lines(page: pymupdf.Page, clip: pymupdf.Rect | None = None,
              header_cut: float = HEADER_CUT, footer_cut: float = FOOTER_CUT):
    out = []
    for b in page.get_text("dict", clip=clip)["blocks"]:
        if b["type"] != 0:
            continue
        for l in b["lines"]:
            t = "".join(s["text"] for s in l["spans"]).strip()
            if not t or max(s["size"] for s in l["spans"]) < 6.5:   # barcode font is 5pt
                continue
            x0, y0, x1, y1 = l["bbox"]
            if y0 < header_cut or y0 > footer_cut:
                continue
            if x0 < 8 or x0 > page.rect.width - 25:   # side-margin text
                continue
            if _garbage(t) or JUNK_RE.search(t):
                continue
            out.append((x0, y0, y1, t))
    return out


def merge_same_row(items, tol: float = 3.0):
    """Merge fragments sitting on the same baseline ('1' + '(a) (i) Convert...')."""
    items = sorted(items, key=lambda r: (round(r[1]), r[0]))
    rows: list[list] = []
    for it in items:
        if rows and abs(rows[-1][0][1] - it[1]) <= tol:
            rows[-1].append(it)
        else:
            rows.append([it])
    merged = []
    for r in rows:
        r.sort(key=lambda z: z[0])
        merged.append((r[0][0], min(z[1] for z in r), max(z[2] for z in r),
                       " ".join(z[3] for z in r)))
    return merged


def clean_cell(c) -> str:
    c = (c or "").replace("\n", " ")
    c = DOTS_RE.sub("", c)
    return re.sub(r"\s+", " ", c).strip()


def table_markdown(tbl) -> str:
    rows = [[clean_cell(c) for c in r] for r in tbl.extract()]
    rows = [r for r in rows if any(r)]
    if not rows:
        return ""
    # drop columns that are empty everywhere
    keep = [i for i in range(max(len(r) for r in rows)) if any(i < len(r) and r[i] for r in rows)]
    rows = [[r[i] if i < len(r) else "" for i in keep] for r in rows]
    if all(len(c) <= 2 for r in rows for c in r) and len({len(r) for r in rows}) == 1 and len(rows[0]) >= 4:
        # bit grid (QP) or shaded answer grid split over several rows (MS) -> "0 0 0 1 1 1 1 0"
        merged = [next((r[i] for r in rows if r[i]), "") for i in range(len(rows[0]))]
        return "[grid] " + " ".join(merged)
    md = ["| " + " | ".join(rows[0]) + " |",
          "|" + "---|" * len(rows[0])]
    md += ["| " + " | ".join(r) + " |" for r in rows[1:]]
    return "\n".join(md)


def inside(b, r, pad=2) -> bool:
    return b[0] >= r[0] - pad and b[2] <= r[2] + pad and b[1] >= r[1] - pad and b[3] <= r[3] + pad


def page_content(page: pymupdf.Page, page_no: int, tables=None, clip=None,
                 header_cut: float = HEADER_CUT, footer_cut: float = FOOTER_CUT) -> list[Line]:
    """Ordered content lines of a page, with tables replaced by markdown pseudo-lines."""
    if tables is None:
        tables = page.find_tables().tables
    tables = [t for t in tables if not junk_table(t)]
    # In question papers a table that starts inside the header band is the
    # barcode/page-number furniture merged with the first question, not a table.
    if header_cut > 0:
        tables = [t for t in tables if t.bbox[1] >= header_cut]
    tboxes = [tuple(t.bbox) for t in tables]
    out: list[Line] = []
    items = raw_lines(page, clip, header_cut, footer_cut)
    free = [it for it in items
            if not any(inside((it[0], it[1], it[0] + 1, it[2]), tb) for tb in tboxes)]
    for x0, y0, y1, t in merge_same_row(free):
        t = DOTS_RE.sub(" ", t)
        t = re.sub(r"\s+", " ", t).strip()
        if t:
            out.append(Line(page_no, x0, y0, y1, t))
    for t, tb in zip(tables, tboxes):
        if clip is not None and not inside(tb, tuple(clip), pad=3):
            continue
        md = table_markdown(t)
        if md:
            out.append(Line(page_no, tb[0], tb[1], tb[3], md, "table"))
    out.sort(key=lambda l: (l.y0, l.x0))
    return out


def crop_png(doc: pymupdf.Document, page_no: int, y0: float, y1: float, path, dpi: int,
             x0: float = 0, x1: float | None = None) -> bool:
    page = doc[page_no]
    dest = Path(path)
    if dest.exists() and dest.stat().st_size > 0:
        return True
    x1 = x1 or page.rect.width
    y0 = max(0, y0)
    y1 = min(page.rect.height, y1)
    if y1 - y0 < 8:
        return False
    pix = page.get_pixmap(clip=pymupdf.Rect(x0, y0, x1, y1), dpi=dpi)
    pix.save(str(path))
    return True
