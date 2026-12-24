import os
import sys
from pathlib import Path

# Make `src` and `scripts` importable when Streamlit runs this file from the app/ folder
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import html
import json
from collections import Counter, defaultdict
from datetime import datetime, time, timezone

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components
from pyvis.network import Network

from scripts.seed_demo import load_demo
from src.storage.graph_store import GraphStore
from src.pipeline import MemoryMesh
from src.schema import Decision, Fact, FactStatus, SourceType, now_utc

st.set_page_config(page_title="MemoryMesh", page_icon="🧠", layout="wide",
                   initial_sidebar_state="expanded")

RESULTS_DIR = ROOT / "evaluation" / "results"
DEPENDENCY_ATTRIBUTES = {"runs_on", "hosted_on", "uses", "depends_on"}
EDGE_COLORS = {"runs_on": "#EF9F27", "hosted_on": "#EF9F27", "uses": "#5DCAA5", "depends_on": "#85B7EB"}

# text colour, background colour
DECISION_STYLE = {
    Decision.ADD: ("#0C447C", "#B5D4F4"),
    Decision.REPLACE: ("#633806", "#FAC775"),
    Decision.MODIFY: ("#26215C", "#CECBF6"),
    Decision.COEXIST: ("#04342C", "#9FE1CB"),
    Decision.REJECT: ("#501313", "#F7C1C1"),
}

DEMO_STORY = [
    ("Server A has been migrated to Python 3.12.", SourceType.DEPLOY_LOG),
    ("Server A is in the Andheri data center in Mumbai.", SourceType.USER),
    ("Mobile app tokens for the auth service expire after 30 days.", SourceType.DOCUMENT),
    ("I think server A still runs Python 2.7?", SourceType.UNKNOWN),
    ("web-app has been moved to server B.", SourceType.DEPLOY_LOG),
    ("redis-cache maxmemory is 8TB.", SourceType.USER),
]

SAMPLE_QUESTIONS = [
    "Which Python version does server A run?",
    "What was server A's Python version in October 2026?",
    "How has server A's Python version changed over time?",
    "When do auth service tokens expire?",
    "Which server does web-app run on?",
]

st.markdown("""
<style>
.block-container {padding-top: 3.5rem; max-width: 1400px;}
.mm-title {font-size: 2.3rem; font-weight: 700; margin: 0;}
.mm-sub {color: #9AA4B2; margin: 0.2rem 0 1.2rem 0;}
.mm-tile {border: 1px solid rgba(255,255,255,0.08); border-radius: 14px; padding: 14px 18px;
          background: rgba(255,255,255,0.03);}
.mm-tile .v {font-size: 1.8rem; font-weight: 700;}
.mm-tile .l {color: #9AA4B2; font-size: 0.85rem;}
.mm-card {border: 1px solid rgba(255,255,255,0.08); border-radius: 14px; padding: 14px 18px;
          margin-bottom: 12px; background: rgba(255,255,255,0.025);}
.mm-msg {font-weight: 600; font-size: 1.02rem; margin-bottom: 8px;}
.mm-muted {color: #9AA4B2; font-size: 0.85rem;}
.mm-fact {margin: 6px 0 2px 0;}
.mm-code {font-family: ui-monospace, monospace; background: rgba(255,255,255,0.07);
          padding: 1px 6px; border-radius: 6px;}
.mm-badge {display: inline-block; padding: 2px 10px; border-radius: 12px; font-weight: 700;
           font-size: 0.75rem; letter-spacing: 0.03em; margin-right: 6px;}
.mm-impact {background: rgba(239,159,39,0.12); border-left: 3px solid #EF9F27; padding: 8px 12px;
            border-radius: 0 8px 8px 0; margin-top: 8px; font-size: 0.9rem;}
.mm-answer {font-size: 1.12rem; line-height: 1.6; margin: 6px 0;}
.mm-legend span {margin-right: 14px; font-size: 0.85rem;}
</style>
""", unsafe_allow_html=True)


# ---------------- Shared state ----------------
@st.cache_resource
def get_mesh() -> MemoryMesh:
    """One MemoryMesh (and one Neo4j connection) shared by the whole app."""
    if os.getenv("MEMORYMESH_DEMO_URI"):
        return MemoryMesh(GraphStore(sandbox="demo"))
    return MemoryMesh()


def database_is_up() -> bool:
    """True if Neo4j answers. A paused or deleted free Aura instance fails here (its address no longer resolves)."""
    try:
        get_mesh().store.driver.verify_connectivity()
        return True
    except Exception:
        return False


if not database_is_up():
    st.markdown("<p class='mm-title'>🧠 MemoryMesh</p>", unsafe_allow_html=True)
    st.warning(
        "**The demo database is paused right now.** MemoryMesh stores its memory in a free Neo4j cloud "
        "database, which pauses itself after a few quiet days until it is restarted. "
        "Please try again a little later."
    )
    st.caption("You can still read how it works, and the evaluation results, in the "
               "[GitHub repository](https://github.com/ravicoder01/memorymesh).")
    st.button("🔁 Try again")
    st.stop()

mesh = get_mesh()
store = mesh.store
st.session_state.setdefault("log", [])
st.session_state.setdefault("answers", [])


def esc(text) -> str:
    return html.escape(str(text))


def badge(decision: Decision) -> str:
    color, background = DECISION_STYLE[decision]
    return f"<span class='mm-badge' style='background:{background};color:{color}'>{decision.value.upper()}</span>"


def method_label(result) -> str:
    if result.method == "llm_judge":
        return "🤖 LLM judge"
    if result.method == "fallback":
        return "🛟 Fail-safe"
    return f"⚙️ Rule · {result.rule}"


def end_of_day(day) -> datetime:
    return datetime.combine(day, time(23, 59, 59), tzinfo=timezone.utc)


def load_result(name: str):
    path = RESULTS_DIR / name
    return json.loads(path.read_text()) if path.exists() else None


def teach(message: str, source: SourceType) -> None:
    with st.spinner("Extracting facts and deciding..."):
        results = mesh.process_message(message, source)
    st.session_state.log.insert(0, {"message": message, "source": source, "results": results})


def ask(question: str) -> None:
    with st.spinner("Searching memory..."):
        answer = mesh.ask(question)
    st.session_state.answers.insert(0, answer)


FACT_COLUMNS = ["subject", "attribute", "value", "context", "status", "source", "trust",
                "valid from", "valid to"]


def teach_from_input() -> None:
    """Callback for the Send button: runs before the page is redrawn, so every view is fresh."""
    message = st.session_state.get("teach_input", "").strip()
    if message:
        teach(message, st.session_state.get("teach_source", SourceType.USER))
        st.session_state.teach_input = ""


def ask_from_input() -> None:
    question = st.session_state.get("ask_input", "").strip()
    if question:
        ask(question)
        st.session_state.ask_input = ""



def facts_table(facts: list[Fact]) -> pd.DataFrame:
    return pd.DataFrame([{
        "subject": f.subject, "attribute": f.attribute, "value": f.value,
        "context": f.context or "", "status": f.status.value, "source": f.source.value,
        "trust": f.confidence, "valid from": f.valid_from.date(),
        "valid to": f.valid_to.date() if f.valid_to else "",
    } for f in facts], columns=FACT_COLUMNS)


def graph_html(facts: list[Fact], focus: str = None) -> str:
    """Draw entities as nodes and dependency facts as arrows. Hover a node to see its facts."""
    net = Network(height="560px", width="100%", bgcolor="#0E1117", font_color="#E6E6E6",
                  directed=True, cdn_resources="remote")
    net.barnes_hut(gravity=-5000, spring_length=170)

    by_subject = defaultdict(list)
    for f in facts:
        by_subject[f.subject].append(f)
    nodes = set(by_subject) | {f.value for f in facts if f.attribute in DEPENDENCY_ATTRIBUTES}

    for name in sorted(nodes):
        own = [f for f in by_subject.get(name, []) if f.attribute not in DEPENDENCY_ATTRIBUTES]
        lines = [f"{f.attribute}{' [' + f.context + ']' if f.context else ''} = {f.value}" for f in own]
        if "server" in name or "worker" in name:
            color = "#EF9F27"
        elif name.endswith("_db") or "cache" in name:
            color = "#5DCAA5"
        else:
            color = "#7F77DD"
        border = "#FFFFFF" if name == focus else color
        net.add_node(name, label=name, title="\n".join([name.upper()] + lines),
                     color={"background": color, "border": border},
                     borderWidth=4 if name == focus else 1, size=16 + 3 * len(lines))

    for f in facts:
        if f.attribute in DEPENDENCY_ATTRIBUTES:
            net.add_edge(f.subject, f.value, label=f.attribute,
                         color=EDGE_COLORS.get(f.attribute, "#888888"), arrows="to",
                         font={"color": "#9AA4B2", "size": 11, "strokeWidth": 0})
    page = net.generate_html()
    # Match the app's dark background and remove the default white frame around the graph
    return page.replace("<body>", "<body style='background:#0E1117;margin:0'>").replace(
        "border: 1px solid lightgray", "border: none")


LEGEND = ("<div class='mm-legend mm-muted'>"
          "<span>🟠 server</span><span>🟢 database / cache</span><span>🟣 service / app</span>"
          "<span style='color:#EF9F27'>→ runs_on</span><span style='color:#5DCAA5'>→ uses</span>"
          " · hover a node to see its facts, drag to rearrange</div>")


# ---------------- Sidebar ----------------
with st.sidebar:
    st.markdown("## 🧠 MemoryMesh")
    st.caption("Conflict-aware long-term memory for AI agents")
    st.markdown("**▶ Demo story**")
    st.caption("Click in order. Each message tests a different decision.")
    for i, (text, src) in enumerate(DEMO_STORY):
        st.button(f"{i + 1}. {text}", key=f"story_{i}", on_click=teach, args=(text, src))
    st.divider()
    def reset_demo() -> None:
        load_demo(store)
        st.session_state.log, st.session_state.answers = [], []

    st.button("🔄 Reset demo memory", on_click=reset_demo, disabled=not store.can_reset)
    st.caption("ShopKart is a made-up company used for the demo.")


# ---------------- Header ----------------
now = now_utc()
current_facts = store.get_all_as_of(now)
events = store.get_events(500)
# Published snapshot at 9d3c809 (docs/evaluation-report.md). Raw live outputs stay local.
phase2_strict = "174/190"
phase2_strict_pct = "91.6%"
phase2_decisions = "190/190"
e2e_v1 = load_result("e2e_v2.json")
e2e = load_result("e2e_v3.json") or e2e_v1

st.markdown("<div style='font-size:2.4rem;font-weight:700;line-height:1.2'>🧠 MemoryMesh</div>"
            "<div style='color:#9AA4B2;font-size:1.05rem;margin:0.3rem 0 1.2rem 0'>Memory that knows "
            "what is true now, what was true before, what to reject, and why.</div>",
            unsafe_allow_html=True)

tiles = [
    (len(current_facts), "facts believed now"),
    (len({f.subject for f in current_facts}), "entities"),
    (len(events), "decisions logged"),
    (f"{phase2_strict} ({phase2_strict_pct})", f"strict memory state · {phase2_decisions} decisions"),
]
for col, (value, label) in zip(st.columns(4), tiles):
    col.markdown(f"<div class='mm-tile'><div class='v'>{value}</div><div class='l'>{label}</div></div>",
                 unsafe_allow_html=True)
st.write("")

tab_teach, tab_ask, tab_graph, tab_time, tab_audit, tab_eval = st.tabs(
    ["💬 Teach", "❓ Ask", "🕸️ Memory graph", "⏳ Time travel", "📋 Audit trail", "📊 Evaluation"])

# ---------------- Teach ----------------
with tab_teach:
    left, right = st.columns([3, 2], gap="large")
    with left:
        c1, c2 = st.columns([3, 1])
        with c1:
            st.text_input("Tell MemoryMesh something", key="teach_input",
                          placeholder="e.g. payments-db was upgraded to PostgreSQL 16")
        with c2:
            st.selectbox("Source", list(SourceType), index=list(SourceType).index(SourceType.USER),
                         format_func=lambda s: s.value, key="teach_source")
        st.button("Send", type="primary", on_click=teach_from_input)

        with st.expander("▶ Demo story — click in order, each message tests a different decision",
                         expanded=not st.session_state.log):
            for i, (text, src) in enumerate(DEMO_STORY):
                st.button(f"{i + 1}. {text}  ·  {src.value}", key=f"tab_story_{i}",
                          on_click=teach, args=(text, src))

        if not st.session_state.log and events:
            # Memory lives in Neo4j, so earlier decisions survive a page refresh
            st.caption("Recent decisions stored in memory (they survive a page refresh):")
            for e in events[:8]:
                st.markdown(f"<div class='mm-card'><div class='mm-msg'>“{esc(e.message)}”</div>"
                            f"{badge(e.decision)} <span class='mm-muted'>{esc(e.source.value)} · "
                            f"{esc(e.method)} — {esc(e.reason)}</span></div>", unsafe_allow_html=True)
        elif not st.session_state.log:
            st.info("Send a message, or run the demo story above.")
        for entry in st.session_state.log:
            parts = [f"<div class='mm-card'><div class='mm-msg'>“{esc(entry['message'])}”</div>"
                     f"<div class='mm-muted'>source: {esc(entry['source'].value)}</div>"]
            if not entry["results"]:
                parts.append("<div class='mm-muted'>No facts found in this message.</div>")
            for item in entry["results"]:
                f, r = item.fact, item.result
                context = f" · context <span class='mm-code'>{esc(f.context)}</span>" if f.context else ""
                parts.append(f"<div class='mm-fact'>{badge(r.decision)} <span class='mm-code'>{esc(f.subject)}</span>"
                             f" → <b>{esc(f.attribute)}</b> = <span class='mm-code'>{esc(f.value)}</span>{context}</div>"
                             f"<div class='mm-muted'>{esc(method_label(r))} — {esc(r.reason)}</div>")
                if item.impacted:
                    names = ", ".join(f"<b>{esc(i['name'])}</b> ({i['hops']} hop{'s' if i['hops'] > 1 else ''})"
                                      for i in item.impacted)
                    parts.append(f"<div class='mm-impact'>⚠️ Impact alert: {names} may be affected.</div>")
            parts.append("</div>")
            st.markdown("".join(parts), unsafe_allow_html=True)
    with right:
        st.markdown("**🧠 What memory believes now**")
        st.dataframe(facts_table(current_facts).drop(columns=["status", "valid to", "trust", "valid from"]),
                     hide_index=True, height=560,
                     column_config={"value": st.column_config.TextColumn(width="large")})

# ---------------- Ask ----------------
with tab_ask:
    st.text_input("Ask MemoryMesh a question", key="ask_input",
                  placeholder="e.g. What was server A's Python version in October 2026?")
    st.button("Ask", type="primary", on_click=ask_from_input)
    st.caption("Try:")
    q_cols = st.columns(len(SAMPLE_QUESTIONS))
    for col, q in zip(q_cols, SAMPLE_QUESTIONS):
        col.button(q, key=f"q_{q}", on_click=ask, args=(q,))

    for a in st.session_state.answers:
        mode = {"current": "🟢 current memory", "history": "📜 full history",
                "as_of": f"⏳ as of {a.when.date()}" if a.when else "⏳ past"}[a.mode]
        lookup = " · ".join(x for x in [a.plan.subject, a.plan.attribute,
                                        f"context {a.plan.context}" if a.plan.context else None] if x)
        st.markdown(f"<div class='mm-card'><div class='mm-msg'>❓ {esc(a.question)}</div>"
                    f"<div class='mm-answer'>{esc(a.text)}</div>"
                    f"<div class='mm-muted'>{mode} · lookup: {esc(lookup or 'nothing found')}</div></div>",
                    unsafe_allow_html=True)
        if a.facts:
            with st.expander(f"Sources used ({len(a.facts)})"):
                table = facts_table(a.facts)
                table.insert(0, "id", [f"[{i + 1}]" for i in range(len(a.facts))])
                st.dataframe(table, hide_index=True)

# ---------------- Memory graph ----------------
with tab_graph:
    st.markdown(LEGEND, unsafe_allow_html=True)
    subjects = sorted({f.subject for f in current_facts})
    focus = st.selectbox("Inspect an entity", ["(none)"] + subjects)
    focus = None if focus == "(none)" else focus
    components.html(graph_html(current_facts, focus), height=570)

    if focus:
        impacted = store.get_impacted(focus)
        if impacted:
            st.markdown("**Depends on it:** " + ", ".join(f"{i['name']} ({i['hops']} hop)" for i in impacted))
        st.markdown(f"**Provenance for `{focus}`** — every version of every attribute, including rejected ones")
        attributes = sorted({f.attribute for f in current_facts if f.subject == focus})
        history = [f for attr in attributes for f in store.get_history(focus, attr)]
        table = facts_table(history)
        table["original message"] = [f.source_detail or "" for f in history]
        st.dataframe(table, hide_index=True)

# ---------------- Time travel ----------------
with tab_time:
    first = store.get_first_date() or now
    day = st.slider("Move through time", min_value=first.date(), max_value=now.date(),
                    value=now.date(), format="DD MMM YYYY")
    then = end_of_day(day)
    past_facts = store.get_all_as_of(then)

    st.markdown(f"**Memory as of {day.strftime('%d %b %Y')}** — {len(past_facts)} facts")
    st.markdown(LEGEND, unsafe_allow_html=True)
    components.html(graph_html(past_facts), height=570)

    def keyed(facts):
        return {(f.subject, f.attribute, f.context or "", f.value) for f in facts}

    added = keyed(current_facts) - keyed(past_facts)
    removed = keyed(past_facts) - keyed(current_facts)
    c1, c2 = st.columns(2)
    with c1:
        st.markdown(f"**Believed then, not now** ({len(removed)})")
        st.dataframe(pd.DataFrame(sorted(removed), columns=["subject", "attribute", "context", "value"]),
                     hide_index=True)
    with c2:
        st.markdown(f"**New or changed since then** ({len(added)})")
        st.dataframe(pd.DataFrame(sorted(added), columns=["subject", "attribute", "context", "value"]),
                     hide_index=True)

# ---------------- Audit trail ----------------
with tab_audit:
    if not events:
        st.info("No decisions yet. Teach MemoryMesh something first.")
    else:
        counts = Counter(e.decision.value for e in events)
        methods = Counter(e.method for e in events)
        c1, c2 = st.columns(2)
        c1.markdown("**Decisions by type**")
        c1.bar_chart(pd.Series(counts, name="decisions"))
        c2.markdown("**Decided by**")
        c2.bar_chart(pd.Series(methods, name="decisions"))
        st.markdown("**Timeline (newest first)**")
        for e in events:
            st.markdown(f"<div class='mm-card'>{badge(e.decision)} <span class='mm-muted'>"
                        f"{e.time.strftime('%d %b %Y %H:%M')} UTC · {esc(e.source.value)} · {esc(e.method)}</span>"
                        f"<div class='mm-msg' style='margin-top:6px'>“{esc(e.message)}”</div>"
                        f"<div class='mm-muted'>{esc(e.reason)}</div></div>", unsafe_allow_html=True)

# ---------------- Evaluation ----------------
with tab_eval:
    st.markdown("#### Phase 2 live evaluation · `9d3c809`")
    st.markdown(
        f"**Decision accuracy** {phase2_decisions} (100%) · "
        "**Strict state accuracy** 174/190 (91.6%) · "
        "**Independent unseen holdout** 20/20 (100% on both metrics)"
    )
    st.caption("Decision accuracy checks the action label. Strict state compares all current facts, "
               "including context and duplicate counts. The 20 author-written holdout cases were "
               "frozen before Phase 2 and are included in the 190 cases.")
    if e2e:
        st.markdown("#### Historical end-to-end results")
        rows = []
        sets = [("dev", "Dev set (used to build the rules)"), ("test", "Held-out test set"),
                ("fresh", "Fresh held-out set (written for v2)"), ("fresh_normal", "  · fresh: normal (35)"),
                ("fresh_hard", "  · fresh: deliberately hard (15)"),
                ("stress", "Stress set (used for v1 error analysis)")]
        for name, label in sets:
            if name not in e2e:
                continue
            s = e2e[name]["summary"]
            rows.append({"set": label, "cases": s["cases"], "decision accuracy %": s["decision_accuracy_pct"],
                         "legacy state accuracy %": s["state_accuracy_pct"], "by rules": s["by_rules"],
                         "by LLM judge": s["by_llm_judge"], "avg latency (s)": s["avg_latency_s"]})
        st.dataframe(pd.DataFrame(rows), hide_index=True)
        st.caption("Legacy state checks changes in values for the target subject and attribute. "
                   "It does not check the complete current fact set.")

        if e2e_v1 and e2e is not e2e_v1:
            st.markdown("#### Historical engine v1 → v2 (decision accuracy %)")
            compare = []
            for name, label in [("test", "Test (30, held out)"), ("stress", "Stress (70)"),
                                ("fresh", "Fresh (50, held out)")]:
                compare.append({
                    "set": label,
                    "v1": e2e_v1[name]["summary"]["decision_accuracy_pct"] if name in e2e_v1 else None,
                    "v2": e2e[name]["summary"]["decision_accuracy_pct"] if name in e2e else None,
                })
            st.dataframe(pd.DataFrame(compare), hide_index=True)
            st.caption("v2 adds sanity checks before the trust rule and version-aware comparison, based on an "
                       "analysis of v1's stress failures. The stress set was used for that analysis, so the "
                       "fresh set is the fair test.")

    versions = []
    for v in ["v1", "v2", "v3", "v4"]:
        data = load_result(f"extraction_{v}.json")
        if data:
            versions.append({"version": v, "key accuracy %": data["summary"]["key_ok"]})
    if versions:
        st.markdown("#### Historical extraction key accuracy by version")
        st.caption("v1 baseline · v2 subject/context rules · v3 entity resolver · v4 schema-aware prompt")
        st.bar_chart(pd.DataFrame(versions).set_index("version"))

    if e2e:
        for name, title in [("fresh", "Fresh held-out cases"), ("test", "Held-out test cases"),
                            ("stress", "Stress test cases")]:
            if name in e2e:
                st.markdown(f"#### Historical · {title}")
                st.dataframe(pd.DataFrame(e2e[name]["cases"])[
                    ["case_id", "expected", "got", "method", "decision_ok", "state_ok", "reason"]]
                    .rename(columns={"state_ok": "legacy_state_ok"}),
                    hide_index=True)
