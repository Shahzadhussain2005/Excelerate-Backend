# 9618 past-paper RAG

Type a topic, get the matching past-paper questions **and** their mark-scheme answers (as the original page crops + text).

```
PDFs (qp+ms) --parse--> parts (leaf = answerable sub-question) --join on id--> tag topics
      --> BM25 (+ dense embeddings) --> RRF --> (rerank) --> group by question --> Streamlit
```

## Run
```bash
pip install -r requirements.txt
# drop files into data/pdfs/ named like 9618-on-25-qp-11.pdf / 9618-on-25-ms-11.pdf
export ANTHROPIC_API_KEY=...            # optional: LLM topic tags + query expansion
python cli.py ingest                    # add --no-llm to use keyword tags only
python cli.py report                    # validation: marks QP == MS, ids match, etc.
python cli.py index                     # optional: dense embeddings (needs sentence-transformers)
python cli.py search "two's complement" --min-marks 2
python eval.py                          # retrieval check (edit eval_queries.json)
streamlit run app.py
```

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
