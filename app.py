import html, json, sqlite3, urllib.request
from datetime import datetime
from pathlib import Path
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from agents import analysis_graph, cleaning_graph, quality, numeric_cols, limits

st.set_page_config(page_title="datatoinsights.ai | Dataset Doctor", page_icon="🩺", layout="wide")
ss = st.session_state
PAGES = ["🏠 Home", "📤 1. Upload", "🔍 2. Diagnose", "🤖 3. AI Agents",
         "🧹 4. Compare", "✅ 5. Results", "📥 6. Download"]
st.markdown("""<style>
.block-container{max-width:1150px;padding-top:3rem}
.hero{background:linear-gradient(120deg,#0f766e,#155e75);color:#fff;padding:2rem;border-radius:18px;margin-bottom:1rem}
.hero h1{color:#fff;margin:0;padding:0}.hero p{margin:.6rem 0 0;font-size:1.1rem}
.agent{border-left:6px solid #0f766e;background:#f0fdfa;color:#134e4a;padding:.7rem 1rem;border-radius:10px;margin-bottom:.6rem}
.agent.wait{border-color:#94a3b8;background:#f1f5f9;color:#475569}
[data-testid="stMetric"]{border:1px solid #94a3b855;border-radius:12px;padding:.8rem}
</style>""", unsafe_allow_html=True)

def db():
    con = sqlite3.connect("history.db")
    con.execute("CREATE TABLE IF NOT EXISTS runs(time TEXT, file TEXT, rows INT, score_before REAL, score_after REAL)")
    return con

def go_to(i):
    ss.page = PAGES[i]

def next_button(label, i):
    st.button(label, type="primary", on_click=go_to, args=(i,))

def need(key, message, page):
    if key not in ss:
        st.info(message)
        next_button("Take me there", page)
        st.stop()

def load(source, name):
    try:
        try:
            raw = pd.read_csv(source)
        except UnicodeDecodeError:
            source.seek(0)
            raw = pd.read_csv(source, encoding="latin-1")
        if raw.empty:
            raise ValueError("The file has no data rows.")
        ss.analysis = analysis_graph.invoke({"raw": raw, "log": []})
        ss.name = name
        ss.run = ss.get("run", 0) + 1
        ss.pop("result", None)
        ss.pop("explain", None)
        ss.pop("error", None)
    except Exception as e:
        ss.error = f"We couldn't read that file. Please check it is a valid CSV. ({e})"
def uploaded():
    if ss.upload:
        load(ss.upload, ss.upload.name)
def gauge(score, title):
    fig = go.Figure(go.Indicator(mode="gauge+number", value=score, title={"text": title},
        gauge={"axis": {"range": [0, 100]}, "bar": {"color": "#0f766e"},
               "steps": [{"range": [0, 60], "color": "#fecaca"}, {"range": [60, 85], "color": "#fde68a"},
                         {"range": [85, 100], "color": "#bbf7d0"}]}))
    fig.update_layout(height=260, margin=dict(t=60, b=10, l=30, r=30))
    st.plotly_chart(fig)
with st.sidebar:
    st.title("🩺 Dataset Doctor")
    st.caption("datatoinsights.ai")
    page = st.radio("Steps", PAGES, key="page")
    done = 2 if "result" in ss else 1 if "analysis" in ss else 0
    st.progress(done / 2, ["Waiting for a file", "File diagnosed", "Data cleaned"][done])
    if "name" in ss:
        st.caption(f"Current file: {ss.name}")
if page == PAGES[0]:
    st.markdown('<div class="hero"><h1>Give your dataset a health check</h1>'
                '<p>Upload a CSV. Seven agents find the problems, you approve the fixes, '
                'and you download clean data.</p></div>', unsafe_allow_html=True)
    next_button("Start a health check", 1)
    con = db()
    h = pd.read_sql("SELECT * FROM runs", con)
    con.close()
    if len(h):
        a, b, c = st.columns(3)
        a.metric("Cleaning runs", len(h))
        b.metric("Average score before", f"{h.score_before.mean():.1f}")
        c.metric("Average score after", f"{h.score_after.mean():.1f}")
        st.plotly_chart(px.bar(h.tail(10), x="time", y=["score_before", "score_after"],
                               barmode="group", hover_data=["file"], title="Your last 10 runs"))
    else:
        for col, title, text in zip(st.columns(3), ["1. Upload", "2. Approve", "3. Download"],
                ["Add any CSV file.", "Choose which fixes to apply.", "Get clean data and a report."]):
            col.subheader(title)
            col.write(text)
elif page == PAGES[1]:
    st.header("Upload your data")
    st.file_uploader("Drop a CSV file here", type="csv", key="upload", on_change=uploaded)
    sample = Path(__file__).with_name("sample_data.csv")
    if sample.exists():
        st.button("No file? Try the sample", on_click=load, args=(sample, sample.name))
    if "error" in ss:
        st.error(ss.error)
    elif "analysis" in ss:
        raw = ss.analysis["raw"]
        st.success(f"{ss.name} is ready: {len(raw)} rows and {raw.shape[1]} columns.")
        st.dataframe(raw.head(20))
        next_button("See the diagnosis", 2)
elif page == PAGES[2]:
    st.header("Diagnosis")
    need("analysis", "Upload a file first.", 1)
    s = ss.analysis
    raw, std, plan = s["raw"], s["std"], s["plan"]
    now = quality(raw, {c: limits(std[c]) for c in numeric_cols(std)})
    left, right = st.columns(2)
    with left:
        gauge(now["Quality score"], "Data health score")
    with right:
        a, b = st.columns(2)
        a.metric("Empty cells", now["Missing cells"], help="Cells with no value")
        b.metric("Repeated rows", now["Duplicate rows"], help="Exact copies of another row")
        a.metric("Format errors", now["Format errors"], help="Wrong type, spacing, case or impossible value")
        b.metric("Unusual values", now["Outliers"], help="Far from the rest. They may still be correct")
    if s["info"]["flagged"]:
        with st.expander("Rows worth a second look"):
            st.dataframe(raw.loc[s["info"]["flagged"]])
    st.subheader("Choose your fixes")
    st.caption("Switch on what you want fixed. Your original file is never changed.")
    explain = {"Missing values": "Some cells are empty.", "Duplicate rows": "Some rows appear more than once.",
               "Inconsistent or invalid format": "Some values are written inconsistently or are invalid."}
    names = {"fill median": "Fill with the middle value", "fill mode": "Fill with the most common value",
             "drop rows": "Remove those rows"}
    chosen = []
    for i, p in enumerate(plan):
        p = dict(p)
        with st.container(border=True):
            a, b = st.columns([3, 2])
            a.markdown(f"**{p['column']}**: {p['count']} affected")
            a.caption(explain.get(p["issue"], f"{p['issue']}. Check before changing: it may be real."))
            p["apply"] = b.toggle("Fix this", p["apply"], key=f"on{ss.run}_{i}")
            if p["issue"] == "Missing values":
                options = ["fill mode", "drop rows"]
                if pd.api.types.is_numeric_dtype(std[p["column"]]):
                    options.insert(0, "fill median")
                p["action"] = b.selectbox("How?", options, format_func=names.get,
                                          key=f"how{ss.run}_{i}")
        chosen.append(p)
    if not plan:
        st.success("Your data looks healthy. You can still run validation.")
    if st.button(f"Apply {sum(p['apply'] for p in chosen)} fixes", type="primary"):
        with st.spinner("Cleaning and checking your data..."):
            res = cleaning_graph.invoke({**s, "plan": chosen, "log": []})
        res["log"] = s["log"] + res["log"]
        ss.result = res
        con = db()
        with con:
            con.execute("INSERT INTO runs VALUES(?,?,?,?,?)",
                        (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), ss.name, len(raw),
                         res["before"]["Quality score"], res["after"]["Quality score"]))
        con.close()
        st.toast("Cleaning complete")
    if "result" in ss:
        st.success("Your clean data is ready.")
        next_button("Compare before and after", 4)
elif page == PAGES[3]:
    st.header("What each agent did")
    need("analysis", "Upload a file to see the agents work.", 1)
    log = ss.get("result", ss.analysis)["log"]
    said = {x["Agent"]: x["Decision"] for x in log}
    for icon, agent in zip("📊🕳👯🚨🧹✅📝", ["Profiling", "Missing Value", "Duplicate Detection",
            "Anomaly Detection", "Data Cleaning", "Validation", "Report"]):
        kind = "agent" if agent in said else "agent wait"
        text = html.escape(said.get(agent, "Waiting for your approval"))
        st.markdown(f'<div class="{kind}"><b>{icon} {agent} Agent</b><br>{text}</div>', unsafe_allow_html=True)
    if st.button("Explain in simple English (needs Ollama)"):
        try:
            body = json.dumps({"model": "llama3.2", "stream": False,
                "prompt": "Explain these data problems to a beginner: " + json.dumps(ss.analysis["plan"])}).encode()
            req = urllib.request.Request("http://localhost:11434/api/generate", body,
                                         {"Content-Type": "application/json"})
            with st.spinner("Thinking..."), urllib.request.urlopen(req, timeout=120) as r:
                ss.explain = json.load(r)["response"]
        except Exception:
            st.warning("Ollama isn't running. Everything else works without it.")
    if "explain" in ss:
        st.write(ss.explain)
elif page == PAGES[4]:
    st.header("Before and after")
    need("result", "Apply your fixes first.", 2)
    raw, clean = ss.result["raw"], ss.result["clean"]
    old = raw.loc[clean.index]
    same = (old.astype(str) == clean.astype(str)) | (old.isna() & clean.isna())
    for c in clean.columns:
        same[c] |= pd.to_numeric(old[c], errors="coerce") == pd.to_numeric(clean[c], errors="coerce")
    a, b = st.columns(2)
    a.metric("Cells changed", int((~same).sum().sum()))
    b.metric("Rows removed", len(raw) - len(clean))
    t1, t2 = st.tabs(["Cleaned (changes highlighted)", "Original"])
    colors = same.head(200).apply(lambda col: col.map(
        lambda ok: "" if ok else "background-color:#fde047;color:#111"))
    t1.dataframe(clean.head(200).style.apply(lambda _: colors, axis=None))
    t2.dataframe(raw.head(200))
    next_button("See the results", 5)
elif page == PAGES[5]:
    st.header("Results")
    need("result", "Apply your fixes first.", 2)
    before, after = ss.result["before"], ss.result["after"]
    a, b = st.columns(2)
    with a:
        gauge(before["Quality score"], "Before")
    with b:
        gauge(after["Quality score"], "After")
    keys = ["Missing cells", "Duplicate rows", "Format errors", "Outliers"]
    for col, k in zip(st.columns(4), keys):
        col.metric(k, after[k], after[k] - before[k], delta_color="inverse")
    left = sum(after[k] for k in keys[:3])
    if left:
        st.warning(f"{left} problems remain. Go back to Diagnose if you want to fix more.")
    else:
        st.success("Validation passed: no empty cells, repeated rows or format errors remain.")
    next_button("Download your files", 6)
else:
    st.header("Download")
    need("result", "Apply your fixes first.", 2)
    a, b = st.columns(2)
    a.download_button("⬇ Clean dataset (CSV)", ss.result["clean"].to_csv(index=False),
                      "cleaned_" + ss.name, "text/csv", type="primary")
    b.download_button("⬇ Quality report", ss.result["report"], "quality_report.txt")
    with st.expander("Preview the report"):
        st.text(ss.result["report"])