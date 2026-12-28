"""Command line entry point.

  python cli.py --subject cs|physics ingest [--no-llm] [--min-year YYYY]
  python cli.py --subject cs|physics syllabus [--active …]
  python cli.py --subject cs|physics index
  python cli.py --subject cs|physics search "…"
  python cli.py --subject cs|physics generate "…" [--difficulty medium] [--paper N]
  python cli.py --subject cs|physics report
"""
import argparse
import importlib
import json
import os
import sys

# Windows consoles (cp1252) choke on syllabus symbols like λ
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def _bootstrap_subject(argv=None):
    """Parse --subject early so config paths bind before other imports."""
    pre = argparse.ArgumentParser(add_help=False)
    pre.add_argument("--subject", default=os.getenv("SUBJECT", "cs"),
                     help="cs|physics (or 9618|9702)")
    pre_args, rest = pre.parse_known_args(argv)
    raw = (pre_args.subject or "cs").strip().lower()
    if raw in ("9618", "computer science", "computer_science"):
        raw = "cs"
    elif raw in ("9702",):
        raw = "physics"
    os.environ["SUBJECT"] = raw
    import config
    importlib.reload(config)
    return rest


def main(argv=None):
    argv = _bootstrap_subject(argv)
    import config
    from ingest import tagger
    tagger.reload_topics()

    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("ingest")
    p.add_argument("--no-llm", action="store_true")
    p.add_argument("--min-year", type=int, help="only ingest papers from this year onward")
    sub.add_parser("index")
    sub.add_parser("report")
    sy = sub.add_parser("syllabus", help="Ingest *_SY.pdf syllabi and rebuild syllabus_topics.json")
    sy.add_argument("--active", help="Active syllabus id/label/year (default: latest)")
    sy.add_argument("--no-topics", action="store_true", help="Skip rewriting syllabus_topics.json")
    s = sub.add_parser("search")
    s.add_argument("query")
    s.add_argument("--year", type=int, action="append")
    s.add_argument("--paper", type=int, action="append")
    s.add_argument("--min-marks", type=int)
    s.add_argument("--topic")
    s.add_argument("-k", type=int, default=5)
    s.add_argument("--rerank", action="store_true")
    s.add_argument("--llm-expand", action="store_true")
    s.add_argument("--no-dense", action="store_true")
    g = sub.add_parser("generate", help="Generate original practice questions from past-paper style")
    g.add_argument("topic", help='e.g. "Database", "8.2", "Kinematics", "1.1"')
    g.add_argument("--difficulty", choices=["easy", "medium", "hard"], default="medium")
    g.add_argument("--paper", type=int, choices=[1, 2, 3, 4, 5])
    g.add_argument("--marks", type=int, help="exact mark total (overrides difficulty band)")
    g.add_argument("-n", type=int, default=1, help="how many questions to generate")
    g.add_argument("--syllabus", help="Active syllabus override (e.g. 9702_2025-2027)")
    g.add_argument("--save", action="store_true", help=f"append to generated.jsonl")
    g.add_argument("--no-dense", action="store_true")
    a = ap.parse_args(argv)

    print(f"[subject] {config.SUBJECT} ({config.SUBJECT_CODE} {config.SUBJECT_NAME})")
    print(f"[paths] pdf={config.PDF_DIR}  out={config.OUT_DIR}")

    if a.cmd == "ingest":
        if a.min_year:
            config.INGEST_MIN_YEAR = a.min_year
        from ingest.build import run
        run(use_llm=not a.no_llm)
    elif a.cmd == "index":
        from rag.index import run
        run()
    elif a.cmd == "syllabus":
        from ingest.syllabus import run as syllabus_run
        from rag import syllabus_store
        summary = syllabus_run(active=a.active, write_topics=not a.no_topics)
        syllabus_store.clear_cache()
        tagger.reload_topics()
        print(json.dumps(summary, indent=2))
    elif a.cmd == "report":
        print(json.dumps(json.loads((config.OUT_DIR / "validation.json").read_text(encoding="utf-8")), indent=2))
    elif a.cmd == "search":
        from rag.search import Searcher, Filters
        s = Searcher(use_dense=not a.no_dense, use_reranker=a.rerank, use_llm_expand=a.llm_expand)
        f = Filters(years=a.year, papers=a.paper, min_marks=a.min_marks, topic_contains=a.topic)
        for n, ghit in enumerate(s.search(a.query, f, top_questions=a.k), 1):
            print(f"\n#{n}  {ghit.label}  Q{ghit.question_no}   score={ghit.score:.4f}")
            for r in ghit.leaves:
                first = r["text"].replace("\n", " ")[:110]
                print(f"   {r['qid']:<10} [{r['marks']}]  {first}")
                print(f"              topics: {', '.join(r.get('topics', []))}")
                ms = r["ms_text"].replace("\n", " ")[:110]
                print(f"              MS: {ms}")
    elif a.cmd == "generate":
        from rag.search import Searcher
        from rag.generate import GenerateRequest, generate_questions, save_generated, resolve_topic
        from rag import syllabus_store
        matched = resolve_topic(a.topic)
        sid = syllabus_store.active_syllabus_id(a.syllabus) or "(none — run: python cli.py --subject … syllabus)"
        print(f"[generate] syllabus={sid}")
        print(f"[generate] topic={a.topic!r} -> {[t['id']+' '+t['name'] for t in matched] or '(keyword search only)'}")
        searcher = Searcher(use_dense=not a.no_dense and config.EMB_FILE.exists())
        req = GenerateRequest(topic=a.topic, difficulty=a.difficulty, paper=a.paper,
                              marks=a.marks, n=a.n, syllabus=a.syllabus)
        items = generate_questions(req, searcher)
        if a.save:
            save_generated(items)
            print(f"[generate] saved {len(items)} item(s) -> {config.GENERATED}")
        for i, q in enumerate(items, 1):
            print(f"\n{'='*60}\n#{i}  {q.qid}  [{q.marks} marks]  novelty={q.novelty_score}  status={q.topic_status}")
            print(f"syllabus: {q.syllabus_id}")
            print(f"topics: {', '.join(q.topics)}")
            print(f"difficulty: {q.difficulty} — {q.difficulty_rationale}")
            if q.stem_text:
                print(f"\nSTEM:\n{q.stem_text}")
            print(f"\nQUESTION:\n{q.text}")
            print(f"\nMARK SCHEME:\n{q.ms_text}")
            print(f"\nstyle sources: {', '.join(q.style_sources[:6])}")

if __name__ == "__main__":
    main()
