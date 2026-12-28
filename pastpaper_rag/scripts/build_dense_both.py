"""Build dense embeddings for cs then physics (sequential, one CPU job)."""
from __future__ import annotations
import importlib
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)


def index_subject(subject: str) -> None:
    os.environ["SUBJECT"] = subject
    import config
    importlib.reload(config)
    from rag import index as rag_index
    importlib.reload(rag_index)
    print(f"\n=== dense index: {subject} ===", flush=True)
    rag_index.run()
    emb = config.EMB_FILE
    print(f"=== done {subject}: {emb} exists={emb.exists()} size={emb.stat().st_size if emb.exists() else 0} ===", flush=True)


def main():
    subjects = sys.argv[1:] or ["physics", "cs"]
    for s in subjects:
        index_subject(s)


if __name__ == "__main__":
    main()
