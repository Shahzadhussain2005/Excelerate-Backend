# Past-paper RAG (9618 + 9702)

Type a topic, get the matching past-paper questions **and** their mark-scheme answers (as the original page crops + text).

```
PDFs (qp+ms) --parse--> parts (leaf = answerable sub-question) --join on id--> tag topics
      --> BM25 (+ dense embeddings) --> RRF --> (rerank) --> group by question --> Streamlit
```

## Run

Multi-subject layout: `data/cs/{pastpapers,out}` and `data/physics/{pastpapers,out}`.
The source corpus under `data/CAIE/<Subject>/<year>/<session>/Paper-N/` is copied
into the matching `pastpapers/` folder for the papers you want indexed.

```bash
pip install -r requirements.txt

# Computer Science
python cli.py --subject cs ingest --no-llm     # parse QP+MS -> records + crops
python cli.py --subject cs index               # dense embeddings (fastembed)
python cli.py --subject cs search "two's complement" -k 5
python eval.py                                 # eval_queries.json (28 CS queries)

# Physics
python cli.py --subject physics ingest --no-llm
python cli.py --subject physics index
python cli.py --subject physics search "Kirchhoff's second law" -k 5
python eval.py --queries eval_physics.json     # 14 physics gold queries

# HTTP sidecar (used by the Node backend's /api/rag proxy)
python -m uvicorn server:app --host 127.0.0.1 --port 8790

# Streamlit UI
streamlit run app.py
```

On PowerShell use `$env:SUBJECT="physics"` for `eval.py`; the CLI takes `--subject`.

**Environment profiles:** `.env` (active), `.env.dev`, `.env.prod`,
`.env.test`. `config.py` loads the backend `.env` and this folder's `.env`.
`--no-llm` uses deterministic keyword tags from `syllabus_topics.json` (CS) or
`syllabus_topics_physics.json` (physics). Leaving `GROQ_API_KEY` / `GEMINI_API_KEY`
blank keeps everything local.

**Trial results:** see [`RESULTS.md`](RESULTS.md) — four papers, 108 parts, part-level
hit@3 0.89 (CS, hybrid) and 1.00 (physics, hybrid), plus known parser gaps.


## Key design decisions
* **Retrieval unit = leaf part** (`1(a)(iii)`), not a fixed-size chunk. Shared stems (instruction-set table, DB schema) are
  stored once as context and trimmed before embedding so they don't make every assembly question look identical.
* **QP<->MS join key** = `(paper_key, question id)`. Fallbacks if the MS groups differently: children / parent.
* **Every part keeps PNG crops** (question, shared context, mark-scheme row), because diagrams, circuits, grids and ER
  diagrams do not survive text extraction. Display uses the crops; search uses text + tags.
* **Topic tags** come from `syllabus_topics.json` (edit it!) via LLM or keyword rules.
* **Validation** runs on every paper; anything with issues is listed by `cli.py ingest` / `cli.py report`.

## Files
`ingest/` parsers, join, tagger | `rag/` index + hybrid search | `cli.py` | `app.py` | `eval.py`
