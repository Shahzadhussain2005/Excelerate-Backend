"""Shared dense embedder — prefers fastembed (ONNX/CPU) over sentence-transformers."""
from __future__ import annotations
from typing import Sequence

import numpy as np

import config

BGE_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


class Embedder:
    def __init__(self):
        self.backend = None
        self._fe = None
        self._st = None
        try:
            import os
            from fastembed import TextEmbedding
            n = os.cpu_count() or 4
            try:
                self._fe = TextEmbedding(model_name=config.EMBED_MODEL, threads=n)
            except TypeError:
                self._fe = TextEmbedding(model_name=config.EMBED_MODEL)
            self.backend = "fastembed"
            print(f"[embed] fastembed {config.EMBED_MODEL} threads={n}", flush=True)
            return
        except Exception as e:
            print(f"[embed] fastembed unavailable ({e}); trying sentence-transformers", flush=True)
        try:
            from sentence_transformers import SentenceTransformer
            import torch
            import os
            n_cpu = os.cpu_count() or 4
            torch.set_num_threads(n_cpu)
            device = "cuda" if torch.cuda.is_available() else "cpu"
            self._st = SentenceTransformer(config.EMBED_MODEL, device=device)
            self._st.max_seq_length = 256
            self.backend = "sentence-transformers"
            print(f"[embed] sentence-transformers {config.EMBED_MODEL} on {device}", flush=True)
        except ImportError:
            raise RuntimeError("Need fastembed or sentence-transformers for dense index")

    def encode(self, texts: Sequence[str], *, batch_size: int | None = None, is_query: bool = False) -> np.ndarray:
        docs = list(texts)
        if is_query:
            docs = [BGE_QUERY_PREFIX + t for t in docs]
        batch = batch_size or config.EMBED_BATCH
        if self._fe is not None:
            # fastembed yields vectors; normalize is built-in for bge models
            vecs = list(self._fe.embed(docs, batch_size=batch))
            return np.asarray(vecs, dtype="float32")
        emb = self._st.encode(
            docs,
            batch_size=batch,
            normalize_embeddings=True,
            show_progress_bar=len(docs) > 32,
            convert_to_numpy=True,
        )
        return np.asarray(emb, dtype="float32")
