"""Streamlit UI:  SUBJECT=physics streamlit run app.py   (or pick subject in sidebar)."""
import importlib
import os

import streamlit as st

st.set_page_config(page_title="Cambridge Past Paper RAG", layout="wide")

with st.sidebar:
    st.header("Subject")
    subj = st.selectbox("Subject", ["cs", "physics"],
                        index=0 if os.getenv("SUBJECT", "cs").lower() in ("cs", "9618") else 1,
                        format_func=lambda x: "Computer Science (9618)" if x == "cs" else "Physics (9702)")
    if os.getenv("SUBJECT") != subj:
        os.environ["SUBJECT"] = subj
        st.cache_resource.clear()
        st.rerun()

os.environ["SUBJECT"] = subj
import config
importlib.reload(config)
from ingest import tagger
tagger.reload_topics()

from rag.search import Searcher, Filters


@st.cache_resource(show_spinner="Loading index...")
def get_searcher(subject: str, dense: bool, rerank: bool, llm_expand: bool):
    os.environ["SUBJECT"] = subject
    importlib.reload(config)
    return Searcher(use_dense=dense, use_reranker=rerank, use_llm_expand=llm_expand)


def show_images(paths, caption=None):
    for p in paths:
        f = config.OUT_DIR / p
        if f.exists():
            st.image(str(f), caption=caption, width="stretch")
            caption = None


def show_leaf(r, expanded_ms=False):
    st.markdown(f"**{r['qid']}** · {r['marks']} mark{'s' if r['marks'] != 1 else ''}"
                f" · {' | '.join(r.get('topics', [])) or 'untagged'}")
    show_images(r["images"])
    with st.expander("Mark scheme", expanded=expanded_ms):
        show_images(r["ms_images"])
        with st.popover("text version"):
            st.text(r["ms_text"])


try:
    probe = get_searcher(subj, False, False, False)
except FileNotFoundError:
    st.error(f"No index yet for {subj}. Run `python cli.py --subject {subj} ingest --no-llm` first.")
    st.stop()

if not probe.records:
    st.error(f"No records for {config.SUBJECT_NAME}. Run ingest first.")
    st.stop()

recs = probe.records
find_tab, gen_tab = st.tabs(["Find past papers", "Generate practice questions"])

with find_tab:
    st.title(f"{config.SUBJECT_CODE} {config.SUBJECT_NAME} past-paper finder")
    with st.sidebar:
        st.header("Filters")
        years = st.multiselect("Year", sorted({r["year"] for r in recs}))
        papers = st.multiselect("Paper", sorted({r["paper"] for r in recs}))
        sessions = st.multiselect("Session", sorted({r["session_name"] for r in recs}))
        min_marks = st.slider("Minimum marks", 0, 12, 0)
        topic = st.selectbox("Topic tag", [""] + sorted({t for r in recs for t in r.get("topics", [])}))
        st.header("Retrieval")
        dense = st.toggle("Dense embeddings", True, help="needs `python cli.py --subject … index`")
        rerank = st.toggle("Cross-encoder rerank", False)
        llm_expand = st.toggle("LLM query expansion", False, help="needs GEMINI_API_KEY")
        n_q = st.slider("Questions to show", 3, 20, 8)

    query = st.text_input("Topic or keywords",
                          placeholder="e.g. kinetic energy, kinematics, two's complement…")
    if query:
        s = get_searcher(subj, dense, rerank, llm_expand)
        f = Filters(years=years or None, papers=papers or None,
                    sessions=[k for k, v in {"on": "Oct/Nov", "fm": "Feb/Mar", "mj": "May/Jun"}.items() if v in sessions] or None,
                    min_marks=min_marks or None, topic_contains=topic or None)
        hits = s.search(query, f, top_questions=n_q)
        if not hits:
            st.warning("No matches. Try fewer filters or a broader term.")
        st.caption(f"{len(hits)} question(s)")
        for g in hits:
            shown = {r["id"] for r in g.leaves}
            with st.container(border=True):
                st.subheader(f"{g.label} - Question {g.question_no}")
                stem_imgs = list(dict.fromkeys(i for r in g.leaves for i in r["stem_images"]))
                if stem_imgs:
                    with st.expander("Shared question context (tables / scenario)"):
                        show_images(stem_imgs)
                for r in g.leaves:
                    show_leaf(r)
                    st.divider()
                others = [r for r in s.full_question(g.paper_key, g.question_no) if r["id"] not in shown]
                if others:
                    with st.expander(f"Other parts of Question {g.question_no} ({len(others)})"):
                        for r in others:
                            show_leaf(r)
                            st.divider()

with gen_tab:
    st.title(f"Generate {config.SUBJECT_NAME} practice questions")
    st.caption("Uses past-paper style and mark schemes as exemplars. Output is original practice — not a real Cambridge question.")
    from rag.generate import GenerateRequest, generate_questions, save_generated, resolve_topic

    col1, col2, col3 = st.columns(3)
    with col1:
        gen_topic = st.text_input("Topic", placeholder="Kinematics, 1.1, Database…", key="gen_topic")
    with col2:
        gen_diff = st.selectbox("Difficulty", ["easy", "medium", "hard"], index=1)
    with col3:
        paper_opts = ["any"] + list(config.SUBJECT_INFO["papers"])
        gen_paper = st.selectbox("Paper", paper_opts, index=0)

    c4, c5, c6 = st.columns(3)
    with c4:
        gen_marks = st.number_input("Exact marks (0 = use difficulty band)", min_value=0, max_value=12, value=0)
    with c5:
        gen_n = st.number_input("How many", min_value=1, max_value=5, value=1)
    with c6:
        gen_save = st.checkbox("Save to generated.jsonl", value=False)

    if gen_topic:
        matched = resolve_topic(gen_topic)
        if matched:
            st.caption("Matched syllabus: " + ", ".join(f'{t["id"]} {t["name"]}' for t in matched))

    if st.button("Generate", type="primary", disabled=not gen_topic):
        if not os.getenv("GEMINI_API_KEY"):
            st.error("Set GEMINI_API_KEY in the environment, then restart Streamlit.")
        else:
            with st.spinner("Retrieving exemplars and calling Gemini…"):
                try:
                    searcher = get_searcher(subj, config.EMB_FILE.exists(), False, False)
                    req = GenerateRequest(
                        topic=gen_topic,
                        difficulty=gen_diff,
                        paper=None if gen_paper == "any" else int(gen_paper),
                        marks=gen_marks or None,
                        n=int(gen_n),
                    )
                    items = generate_questions(req, searcher)
                    if gen_save:
                        save_generated(items)
                        st.success(f"Saved {len(items)} item(s) to {config.GENERATED}")
                    st.session_state["generated_items"] = [q.to_dict() for q in items]
                except Exception as e:
                    st.error(str(e))

    for i, q in enumerate(st.session_state.get("generated_items") or [], 1):
        with st.container(border=True):
            st.subheader(f"#{i}  {q['qid']}  ·  {q['marks']} marks  ·  novelty {q['novelty_score']}")
            st.caption(f"{q['difficulty']}: {q.get('difficulty_rationale', '')}")
            if q.get("topics"):
                st.markdown("**Topics:** " + " · ".join(q["topics"]))
            if q.get("stem_text"):
                st.markdown("**Stem**")
                st.write(q["stem_text"])
            st.markdown("**Question**")
            st.write(q["text"])
            with st.expander("Mark scheme", expanded=True):
                st.text(q["ms_text"])
            with st.expander("Style sources (past papers used as exemplars)"):
                st.write(", ".join(q.get("style_sources") or []))
