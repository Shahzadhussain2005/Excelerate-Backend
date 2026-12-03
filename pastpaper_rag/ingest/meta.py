"""Filename metadata.

Accepts both layouts:
  9618-on-25-qp-11.pdf          subject 9618, Oct/Nov 2025, paper 1 variant 1
  9618_s21_qp_11.pdf            Cambridge name: s=May/Jun, w=Oct/Nov, m=Feb/Mar
"""
from __future__ import annotations
import re
from dataclasses import dataclass, asdict
from pathlib import Path

FNAME_RE = re.compile(r"^(?P<subject>\d{4})-(?P<session>[a-z]{2})-(?P<yy>\d{2})-(?P<kind>qp|ms)-(?P<pv>\d{2})\.pdf$", re.I)
CAMBRIDGE_RE = re.compile(r"^(?P<subject>\d{4})_(?P<session>[swm])(?P<yy>\d{2})_(?P<kind>qp|ms)_(?P<pv>\d{2})\.pdf$", re.I)
SESSIONS = {"on": "Oct/Nov", "fm": "Feb/Mar", "mj": "May/Jun"}
CAMBRIDGE_SESSION = {"s": "mj", "w": "on", "m": "fm"}


@dataclass(frozen=True)
class PaperKey:
    subject: str
    session: str      # on | fm | mj
    year: int
    paper: int
    variant: int

    @property
    def key(self) -> str:
        return f"{self.subject}_{self.session}_{self.year}_{self.paper}{self.variant}"

    @property
    def label(self) -> str:
        return f"{SESSIONS.get(self.session, self.session)} {self.year} · Paper {self.paper} Variant {self.variant}"

    def meta(self) -> dict:
        d = asdict(self)
        d.update(key=self.key, label=self.label, session_name=SESSIONS.get(self.session, self.session))
        return d


def _key(subject: str, session: str, yy: str, pv: str) -> PaperKey:
    return PaperKey(subject, session, 2000 + int(yy), int(pv[0]), int(pv[1]))


def parse_name(path: Path):
    name = path.name
    m = FNAME_RE.match(name)
    if m:
        return _key(m["subject"], m["session"].lower(), m["yy"], m["pv"]), m["kind"].lower()
    m = CAMBRIDGE_RE.match(name)
    if not m:
        return None
    session = CAMBRIDGE_SESSION[m["session"].lower()]
    return _key(m["subject"], session, m["yy"], m["pv"]), m["kind"].lower()


def discover(pdf_dir: Path) -> dict[PaperKey, dict[str, Path]]:
    """Pair qp/ms files anywhere under pdf_dir (year / session / paper folders)."""
    found: dict[PaperKey, dict[str, Path]] = {}
    for p in sorted(pdf_dir.rglob("*.pdf")):
        r = parse_name(p)
        if r:
            found.setdefault(r[0], {})[r[1]] = p
    return found
