"""Build / load the retrieval index (BM25 always; dense embeddings if sentence-transformers is installed)."""
from __future__ import annotations
import json
import re
import numpy as np

import config

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def stem(tok: str) -> str:
    """Tiny suffix stripper: enough to match 'registers'/'register', 'compressing'/'compress'."""
    for suf in ("ing", "ed", "es", "s"):
        if tok.endswith(suf) and len(tok) - len(suf) >= 4:
            return tok[: -len(suf)]
    return tok


def tokenize(text: str) -> list[str]:
    text = text.lower().replace("’", "'").replace("'s", "s")
    return [stem(t) for t in _TOKEN_RE.findall(text)]


def _plain(text: str, limit: int) -> str:
    text = re.sub(r"\|[-|]+\|", " ", text)           # markdown table rules
    text = text.replace("|", " ").replace("[grid]", " ")
    return re.sub(r"\s+", " ", text).strip()[:limit]


def stem_for_embedding(stem_text: str) -> str:
    """Shared stems (instruction-set tables, schemas) repeat across many questions.
    Keep only prose + table header so assembly questions don't all look identical."""
    lines = []
    for ln in stem_text.splitlines():
        if ln.startswith("|"):
            if "---" in ln:
                continue
            if not any(x.startswith("|") for x in lines[-1:]):   # keep only first (header) row
                lines.append(ln)
            continue
        lines.append(ln)
    return _plain(" ".join(lines), 350)


def search_text(r: dict, for_bm25: bool) -> str:
    """The string that represents a leaf in the index.
    Topic tags and keywords are repeated for BM25 to up-weight them (poor man's field boosting)."""
    tags = " ".join(r.get("topics", []))
    kws = " ".join(r.get("keywords", []))
    if for_bm25:
        boost = (tags + " " + kws + " ") * 2
        return " ".join([
            boost,
            r.get("summary", ""),
            stem_for_embedding(r.get("stem_text", "")),
            _plain(r["text"], 900),
            _plain(r.get("ms_text", ""), 900),
        ])
    # Dense: keep under ~300 chars so CPU ONNX stays fast
    return " ".join([
        tags,
        " ".join(r.get("keywords", [])[:8]),
        (r.get("summary") or "")[:120],
        _plain(r.get("stem_text", ""), 80),
        _plain(r["text"], 160),
        _plain(r.get("ms_text", ""), 100),
    ])


def load_records() -> list[dict]:
    with open(config.RECORDS, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


def build_embeddings(records: list[dict]) -> bool:
    try:
        from rag.embedder import Embedder
    except Exception as e:
        print(f"[index] dense embedder unavailable ({e}) -> BM25-only")
        return False
    batch = config.EMBED_BATCH
    docs = [search_text(r, for_bm25=False) for r in records]
    print(f"[index] embedding {len(docs)} docs batch={batch}", flush=True)
    enc = Embedder()
    chunks = []
    step = max(batch, 256)
    for i in range(0, len(docs), step):
        part = docs[i : i + step]
        chunks.append(enc.encode(part, batch_size=batch))
        done = min(i + len(part), len(docs))
        print(f"[index] {done}/{len(docs)}", flush=True)
    emb = np.vstack(chunks)
    np.save(config.EMB_FILE, emb.astype("float32"))
    print(f"[index] embedded {len(docs)} parts via {enc.backend} -> {config.EMB_FILE}", flush=True)
    return True


def run():
    records = load_records()
    if config.EMB_FILE.exists():
        config.EMB_FILE.unlink()
    build_embeddings(records)
    print(f"[index] {len(records)} records ready (BM25 is built in memory at load time - it takes milliseconds)")
