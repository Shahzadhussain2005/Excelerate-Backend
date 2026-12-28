# RAG retrieval trial — results

**Date:** 3 December 2026  
**Scope:** a handpicked slice of `data/CAIE/` run through the `pastpaper_rag`
pipeline (parse → leaf parts → tags → BM25 + dense → RRF → question groups).

## Papers indexed

The full corpus is 1,811 PDFs (Computer Science 281, Physics 1,530) across 2002–2026.
This trial indexes four papers so the pipeline can be inspected end to end:

| Subject | Paper | Session | Staged file | Parts |
| --- | --- | --- | --- | ---: |
| Computer Science 9618 | Paper 1 Variant 1 | May/June 2024 | `9618_s24_qp_11.pdf` + `ms_11` | 25 |
| Computer Science 9618 | Paper 2 Variant 2 | May/June 2024 | `9618_s24_qp_22.pdf` + `ms_22` | 22 |
| Computer Science 9618 | Paper 1 Variant 1 | Oct/Nov 2025 | `9618_w25_qp_11.pdf` + `ms_11` | 34 |
| Physics 9702 | Paper 2 Variant 2 | May/June 2024 | `9702_s24_qp_22.pdf` + `ms_22` | 27 |

Total: **108 answerable parts** (81 CS, 27 physics) with question and mark-scheme
page crops (193 CS images, 66 physics images).

The 9618 Oct/Nov 2025 paper was added deliberately because
`eval_queries.json` already contains 28 hand-written gold queries for it; the two
2024 CS papers act as distractors. Physics uses a new 14-query gold file,
`eval_physics.json`.

## Pipeline used

```
QP + MS PDFs
  → leaf parts (one per answerable sub-question)
  → keyword topic tags
  → BM25 (always) + dense embeddings (fastembed, BAAI/bge-small-en-v1.5)
  → reciprocal-rank fusion
  → group by question
```

Dense embeddings were built for both subjects. No LLM tagging or query expansion
was used (no `GROQ_API_KEY`/`GEMINI_API_KEY` was set), so tags are deterministic
keyword tags.

## Retrieval quality

Part-level metrics, top 10 candidates:

| Subject | Retriever | Queries | hit@1 | hit@3 | hit@5 | MRR |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Computer Science | BM25 only | 28 | 0.50 | 0.86 | 0.89 | 0.66 |
| Computer Science | **BM25 + dense** | 28 | **0.54** | **0.89** | **0.93** | **0.71** |
| Physics | BM25 only | 14 | 0.79 | 1.00 | 1.00 | 0.87 |
| Physics | **BM25 + dense** | 14 | **0.86** | **1.00** | **1.00** | **0.92** |

Read this as: the correct part is in the top 3 for ~89% of the CS queries and
100% of the physics queries; dense fusion adds ~4–7 points at rank 1.

The physics numbers are optimistic by construction: the queries were written
from the paper's own wording, and the physics corpus is a single paper. The CS
queries are human-written, cover a full theory paper, and compete against two
distractor papers, so they are the more realistic signal.

### CS queries that ranked outside the top 3

| Query | Gold part | Result |
| --- | --- | --- |
| `bitmap file size calculation` | `7(d)(i)` | rank 4 — the correct part is in the same question group as `7(d)(ii)/(iii)` |
| `pharming` | `8(a)` | question 8 retrieved as one merged record `8`, so the part id cannot match |
| `AI homework social impact` | `8(c)` | same merged-record issue in question 8 |

The last two are parser granularity, not ranking: the correct question is
retrieved first. If scored at question level they are hits.

### Physics queries that ranked outside rank 1

| Query | Gold part | Rank |
| --- | --- | ---: |
| `terminal velocity of a skydiver` | `2(a)(i)` | 2 (the force/acceleration part `2(b)` ranks first) |
| `resultant force and acceleration of a falling skydiver` | `2(b)` | 3 |

## Example retrievals

**CS — `two's complement` → correct part at rank 1**

```text
#1  Oct/Nov 2025 · Paper 1 Variant 1  Q1
   1(a)(iii)  [2]  Convert the 12-bit two's complement binary integer into denary.
                   Show your working.
              MS: 1 mark for the working / 1 mark for the correct denary value
```

**CS — `referential integrity` → correct part at rank 1**

```text
#1  Oct/Nov 2025 · Paper 1 Variant 1  Q2
   2(d)  [3]  Explain what is meant by referential integrity ...
        MS: Referential integrity ensures that related data ... (1 mark per point, max 3)
```

**CS — `XOR instruction accumulator` → correct question group at rank 1**

```text
#1  Oct/Nov 2025 · Paper 1 Variant 1  Q4
   4(b)  [1]  Write the contents of the ACC after XOR &12 ...
        MS: 1 1 1 1 0 0 0 1
```

**Physics — `resistivity of a copper lightning rod` → rank 1**

```text
#1  May/Jun 2024 · Paper 2 Variant 2  Q3
   3(c)(i)  [3]  The resistance ... is 9.6 Ω. The resistivity of copper is 1.7 × 10⁻⁸ Ω m.
                 Determine the radius ...
            MS: R = ρL / A ... r = 2.3 × 10⁻⁴ m
```

**Physics — `elastic potential energy stored in a spring` → rank 1**

```text
#1  May/Jun 2024 · Paper 2 Variant 2  Q4
   4(a)  [2]  The spring obeys Hooke's law ... Calculate the elastic potential energy ...
        MS: E = ½kx² ... E = 9.3 × 10⁻² J
```

**Physics — `Kirchhoff's second law` → rank 1**

```text
#1  May/Jun 2024 · Paper 2 Variant 2  Q5
   5(a)  [1]  State Kirchhoff's second law.
        MS: sum of e.m.f.(s) = sum of p.d.(s) around a (closed) loop
```

## Parser fixes made during the trial

The trial exposed real ingest bugs, now fixed:

1. **False-positive page tables (CS O/N 2025).** `page.find_tables()` merged the
   barcode, margin furniture and the first question into one full-page table,
   hiding the question number and labels. `ingest/pdfutil.py` now discards tables
   that contain page-furniture markers or start inside the header band. This took
   the O/N 2025 paper from 0 parsed questions to 34 parts.
2. **Physics mark codes.** 9702 mark schemes use `C1/A1/B1/M1` codes, one per
   mark, not numeric totals. `ingest/parse_ms.py` now counts codes and no longer
   double-counts continuation rows. Physics mark mismatches went from 21 parts to
   zero.
3. **Physics topic list.** Added `syllabus_topics_physics.json` (25 topics) and a
   `config.py` fallback so physics tagging does not borrow the 9618 topic list.
4. **Reusable evaluation.** `eval.py` now accepts `--queries <file>`, so any
   subject can be scored against a gold set.

## Known limitations

- **9618 O/N 2025 Q8** is a table-based multi-part question; it remains one
  record (`8` instead of `8(a)`, `8(b)`, `8(c)`). Two eval queries are scored as
  misses even though the correct question is retrieved.
- **Missing MS joins:** CS 9618/22 has 3 QP parts without a joined mark scheme
  (`2(a)`, `4`, `8(a)`); 9618/11 has `6(c)(i)` with no marks box. Physics
  `2(c)(i)`, `7(a)` and `7(b)` have no MS join.
- **Physics 9702/42** (May/June 2024) was attempted and excluded: PyMuPDF raised
  a system error while rendering it, and the question numbers were not split
  correctly (many questions collapsed to question 2). It is not in the index.
- **No LLM layer:** tags and query expansion are keyword-only in this run.
- **Small corpus:** 108 parts vs. 1,811 PDFs on disk. BM25 is intrinsically
  noisy with this little text; the dense fusion helps.
- **Images are generated but gitignored** under `data/<subject>/out/images/`.

## Served through the backend

The FastAPI sidecar and the Node proxy were verified end to end:

```bash
# sidecar
python -m uvicorn server:app --host 127.0.0.1 --port 8790

# Node proxy (backend running on :8787)
GET  /api/rag/health
GET  /api/rag/search?q=two%27s%20complement&subject=cs&top=2
POST /api/rag/search  {"query":"Kirchhoff second law","subject":"physics","top_questions":2}
```

`/api/rag/health` reports both indexes (`cs`: 81 records / 384-d embeddings;
`physics`: 27 records). The CS query returns `1(a)(iii)` first and the physics
query returns `5(a)` first, each with its mark scheme.

## Reproduce

From `backend/pastpaper_rag`:

```bash
# Computer Science
python cli.py --subject cs ingest --no-llm
python cli.py --subject cs index
python eval.py

# Physics
python cli.py --subject physics ingest --no-llm
python cli.py --subject physics index
python eval.py --queries eval_physics.json

# Try a query
python cli.py --subject cs search "two's complement" -k 3
python cli.py --subject physics search "Kirchhoff's second law" -k 3
```

On PowerShell, set the subject with `$env:SUBJECT="physics"` before `python eval.py`;
the CLI's `--subject` flag handles it for `ingest`, `index` and `search`.

## Files produced

| Path | What it is |
| --- | --- |
| `data/cs/out/records.jsonl` | 81 CS leaf records (text, mark scheme, topics, image paths) |
| `data/cs/out/embeddings.npy` | 81 dense vectors (122 KB) |
| `data/cs/out/validation.json` | per-paper QP/MS consistency report |
| `data/physics/out/records.jsonl` | 27 physics leaf records |
| `data/physics/out/embeddings.npy` | 27 dense vectors (41 KB) |
| `data/physics/out/validation.json` | physics consistency report |
| `eval_physics.json` | 14 gold physics queries |
| `syllabus_topics_physics.json` | 9702 topic list for keyword tagging |
| `results/summary.json` | machine-readable metrics and paper list |
| `results/cs_eval.txt` | CS per-query rank output |
| `results/physics_eval.txt` | physics per-query rank output |

The `data/` tree is gitignored; records and crops stay local.

## Environment profiles added

| File | Purpose |
| --- | --- |
| `backend/.env` | active development environment (copy of `.env.dev`) |
| `backend/.env.dev` | local API + LibSQL + RAG sidecar |
| `backend/.env.prod` | Turso/Vercel placeholders |
| `backend/.env.test` | isolated test DB and port |
| `backend/pastpaper_rag/.env` | active RAG development environment |
| `backend/pastpaper_rag/.env.dev` | RAG model paths and flags |
| `backend/pastpaper_rag/.env.prod` | deployed RAG paths and API keys |
| `backend/pastpaper_rag/.env.test` | CPU-light test settings |

`.env.*` profiles are gitignored; `.env.example` stays tracked.
