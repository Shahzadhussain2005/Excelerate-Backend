"""Central settings. Override with environment variables.

Multi-subject layout:
  data/cs/pastpapers|syllabus|out
  data/physics/pastpapers|syllabus|out

  SUBJECT=cs|physics   (default cs)
"""
import os
from pathlib import Path

ROOT = Path(__file__).parent

# Load backend .env (and local pastpaper_rag/.env) so GROQ_API_KEY reaches uvicorn
try:
    from dotenv import load_dotenv

    load_dotenv(ROOT.parent / ".env", override=False)
    load_dotenv(ROOT / ".env", override=False)
except Exception:
    pass

SUBJECTS = {
    "cs": {
        "code": "9618",
        "name": "Computer Science",
        "dir": "cs",
        "papers": [1, 2, 3, 4],
        # section numbers -> typical papers
        "as_sections": set(range(1, 13)),
        "alevel_sections": set(range(13, 21)),
    },
    "physics": {
        "code": "9702",
        "name": "Physics",
        "dir": "physics",
        "papers": [1, 2, 3, 4, 5],
        "as_sections": set(range(1, 12)),      # topics 1-11
        "alevel_sections": set(range(12, 26)),  # topics 12-25
    },
}

_raw = (os.getenv("SUBJECT") or "cs").strip().lower()
if _raw in ("9618", "computer science", "computer_science"):
    _raw = "cs"
elif _raw in ("9702",):
    _raw = "physics"
SUBJECT = _raw if _raw in SUBJECTS else "cs"
SUBJECT_INFO = SUBJECTS[SUBJECT]
SUBJECT_CODE = SUBJECT_INFO["code"]
SUBJECT_NAME = SUBJECT_INFO["name"]

DATA_ROOT = ROOT / "data" / SUBJECT_INFO["dir"]
# Back-compat: if subject dir missing but legacy paths exist, use them for cs
if SUBJECT == "cs" and not (DATA_ROOT / "pastpapers").exists():
    if (ROOT / "data" / "pastpapers").exists():
        DATA_ROOT = ROOT / "data"

PDF_DIR = Path(os.getenv("PDF_DIR", DATA_ROOT / "pastpapers"))
SYLLABUS_DIR = Path(os.getenv("SYLLABUS_DIR", DATA_ROOT / "syllabus"))
OUT_DIR = Path(os.getenv("OUT_DIR", DATA_ROOT / "out"))
IMG_DIR = OUT_DIR / "images"
RECORDS = OUT_DIR / "records.jsonl"
EMB_FILE = OUT_DIR / "embeddings.npy"
TAG_CACHE = OUT_DIR / "tag_cache.json"
EXPAND_CACHE = OUT_DIR / "expand_cache.json"
SYLLABUS_TOPICS = Path(os.getenv("SYLLABUS_TOPICS", OUT_DIR / "syllabus_topics.json"))
# legacy root file fallback for cs
if SUBJECT == "cs" and not SYLLABUS_TOPICS.exists() and (ROOT / "syllabus_topics.json").exists():
    SYLLABUS_TOPICS = ROOT / "syllabus_topics.json"
# physics topic list (hand-built; the CS syllabus file has 9618 ids only)
if SUBJECT == "physics" and not SYLLABUS_TOPICS.exists() and (ROOT / "syllabus_topics_physics.json").exists():
    SYLLABUS_TOPICS = ROOT / "syllabus_topics_physics.json"

# bge-small is much faster on CPU; override with EMBED_MODEL=BAAI/bge-base-en-v1.5 if preferred
EMBED_MODEL = os.getenv("EMBED_MODEL", "BAAI/bge-small-en-v1.5")
EMBED_BATCH = int(os.getenv("EMBED_BATCH", "64"))
RERANK_MODEL = os.getenv("RERANK_MODEL", "BAAI/bge-reranker-base")
# Groq preferred when GROQ_API_KEY is set; override with LLM_MODEL / LLM_PROVIDER
_llm_provider = (os.getenv("LLM_PROVIDER") or "auto").strip().lower()
if _llm_provider == "auto":
    if os.getenv("GROQ_API_KEY"):
        _llm_provider = "groq"
    elif os.getenv("GEMINI_API_KEY"):
        _llm_provider = "gemini"
    else:
        _llm_provider = "none"
LLM_PROVIDER = _llm_provider
_default_model = {
    "groq": "qwen/qwen3.8-27b",
    "gemini": "gemini-2.5-flash",
}.get(LLM_PROVIDER, "qwen/qwen3.8-27b")
LLM_MODEL = os.getenv("LLM_MODEL", _default_model)
IMG_DPI = 130
GENERATED = OUT_DIR / "generated.jsonl"
SYLLABUS_OUTCOMES = OUT_DIR / "syllabus_outcomes.jsonl"
SYLLABUS_VERSIONS = OUT_DIR / "syllabus_versions.json"
ACTIVE_SYLLABUS = os.getenv("ACTIVE_SYLLABUS")
NOVELTY_MAX_SIM = float(os.getenv("NOVELTY_MAX_SIM", "0.88"))
MMR_ENABLED = os.getenv("MMR_ENABLED", "1") not in ("0", "false", "False")
MMR_LAMBDA = float(os.getenv("MMR_LAMBDA", "0.65"))
MMR_LAMBDA_NEW = float(os.getenv("MMR_LAMBDA_NEW", "0.55"))
MMR_POOL = int(os.getenv("MMR_POOL", "40"))
PER_PAPER_CAP = int(os.getenv("PER_PAPER_CAP", "2"))
# Optional filter when (re)running ingest; leave unset to use all PDFs on disk
INGEST_MIN_YEAR = int(os.getenv("INGEST_MIN_YEAR", "0") or "0") or None

# Optional remote Qdrant. Dense search currently uses embeddings.npy locally.
QDRANT_URL = os.getenv("QDRANT_URL") or None
QDRANT_API_KEY = os.getenv("QDRANT_API_KEY") or None
QDRANT_COLLECTION = os.getenv("QDRANT_COLLECTION", f"excelerate_{SUBJECT}_leaves")
