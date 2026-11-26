"""
app.py  --  the web interface (Streamlit). Run with:  streamlit run app.py
Streamlit re-runs this whole file top-to-bottom every time the user clicks something.
"""
import os
from pathlib import Path

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from analyzer import DEFAULT_MODEL, analyze_with_ai, friendly_error
from log_parser import baseline_severity, parse_logs, summarize

load_dotenv()  # reads GEMINI_API_KEY from a local .env file if present
SAMPLE_DIR = Path(__file__).parent / "sample_logs"
SEV_COLORS = {"Critical": "#b71c1c", "High": "#e65100", "Medium": "#f9a825", "Low": "#2e7d32", "Unknown": "#616161"}

st.set_page_config(page_title="AI Incident Analyzer", page_icon="🚨", layout="wide")
st.title("🚨 AI-Powered Incident Analyzer")
st.caption("Paste or upload application logs → get a triage report: errors, likely cause, severity, next steps, shareable summary. "
           "Uses sample/simulated data only.")

# ---------- Sidebar: settings ----------
with st.sidebar:
    st.header("Settings")
    api_key = st.text_input("Gemini API key", type="password",
                            value=os.getenv("GEMINI_API_KEY", ""),
                            help="Free key: https://aistudio.google.com/app/apikey")
    model = st.text_input("Model", value=DEFAULT_MODEL,
                          help="Change this if the default isn't available on your free tier.")
    st.markdown("---")
    st.markdown("**How it works**\n1. Python parses logs & counts patterns\n2. Gemini reasons over the facts\n"
                "3. Code checks the AI's quoted evidence is real\n4. You get a report + shareable summary")

# ---------- Input ----------
samples = sorted(SAMPLE_DIR.glob("*.log"))
tab_sample, tab_paste, tab_upload = st.tabs(["📁 Sample logs", "📋 Paste logs", "⬆️ Upload file"])
raw_logs = ""
with tab_sample:
    choice = st.selectbox("Pick a sample incident", [p.name for p in samples]) if samples else None
    if choice:
        raw_logs = (SAMPLE_DIR / choice).read_text(encoding="utf-8")
        with st.expander("Preview log"):
            st.code(raw_logs, language="log")
with tab_paste:
    pasted = st.text_area("Paste log text here", height=250)
    if pasted.strip():
        raw_logs = pasted
with tab_upload:
    up = st.file_uploader("Upload a .log or .txt file", type=["log", "txt"])
    if up is not None:
        raw_logs = up.getvalue().decode("utf-8", errors="replace")
st.caption("Priority if several are filled: Upload > Paste > Sample.")

analyze_clicked = st.button("🔍 Analyze incident", type="primary", disabled=not raw_logs.strip())

# ---------- Processing ----------
if analyze_clicked:
    entries = parse_logs(raw_logs)
    stats = summarize(entries)
    base_sev, base_reason = baseline_severity(stats)
    report, error = None, None
    if not api_key:
        error = "Enter your Gemini API key in the sidebar to get the AI analysis. (The log statistics below still work.)"
    else:
        with st.spinner("Gemini is analyzing the logs..."):
            try:
                report = analyze_with_ai(stats, entries, raw_logs, api_key=api_key, model=model)
            except Exception as exc:  # show a friendly message instead of a crash
                error = friendly_error(exc)
    st.session_state["result"] = dict(stats=stats, base=(base_sev, base_reason), report=report, error=error)

# ---------- Output ----------
res = st.session_state.get("result")
if res:
    stats, report = res["stats"], res["report"]
    st.divider()
    if res["error"]:
        st.warning(res["error"])

    # Quick stats (from code, not AI)
    st.subheader("📊 Log statistics (computed by code)")
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Log entries", stats["total_lines"])
    c2.metric("Errors", stats["error_count"])
    c3.metric("Warnings", stats["warn_count"])
    c4.metric("Services with errors", len(stats["services_with_errors"]))
    left, right = st.columns(2)
    with left:
        st.markdown("**Entries by level**")
        st.bar_chart(pd.Series(stats["level_counts"], name="count"))
    with right:
        st.markdown("**Errors by service**")
        if stats["services_with_errors"]:
            st.bar_chart(pd.Series(stats["services_with_errors"], name="errors"))
        else:
            st.info("No ERROR/FATAL entries found.")
    st.markdown("**Repeated failure patterns**")
    if stats["top_patterns"]:
        st.dataframe(pd.DataFrame(stats["top_patterns"])[["count", "level", "services", "first_seen", "last_seen", "pattern"]],
                     hide_index=True)
    else:
        st.info("No warnings or errors found.")

    if report:
        st.divider()
        st.subheader("🤖 AI incident analysis")
        sev = report["severity"]
        st.markdown(
            f"<div style='padding:12px 16px;border-radius:8px;background:{SEV_COLORS.get(sev, '#616161')};color:white;"
            f"font-size:1.2rem'><b>Severity: {sev}</b> &nbsp;|&nbsp; AI confidence: {report['confidence']}</div>",
            unsafe_allow_html=True)
        st.write("")
        st.markdown(f"**Why this severity:** {report['severity_reason']}")
        base_sev, base_reason = res["base"]
        if base_sev != sev:
            st.warning(f"⚠️ Rule-based baseline says **{base_sev}** ({base_reason}). AI and rules disagree: review before trusting either.")
        else:
            st.caption(f"✅ Matches rule-based baseline ({base_sev}): {base_reason}")

        st.markdown("### Key errors")
        st.write(report["key_errors_summary"])

        col_e, col_a = st.columns(2)
        with col_e:
            st.markdown("### ✅ Evidence (from the logs)")
            if not report["evidence"]:
                st.write("_No evidence quoted._")
            for ev in report["evidence"]:
                badge = "🟢 verified in logs" if ev.get("verified") else "🔴 NOT found in logs, treat with caution"
                st.code(ev.get("log_line", ""), language="log")
                st.caption(f"{ev.get('observation', '')}  \n{badge}")
        with col_a:
            st.markdown("### ❓ Assumptions (not proven by the logs)")
            for a in report["assumptions"] or ["None stated."]:
                st.markdown(f"- {a}")
            if report["missing_information"]:
                st.markdown("**Missing information that would help:**")
                for m in report["missing_information"]:
                    st.markdown(f"- {m}")

        st.markdown("### 🎯 Likely cause (hypothesis)")
        st.info(report["likely_cause"])

        st.markdown("### 🛠️ Troubleshooting steps")
        for i, step in enumerate(report["troubleshooting_steps"], 1):
            st.markdown(f"{i}. {step}")

        esc = report["escalation"]
        st.markdown("### 📣 Escalation")
        if esc.get("needed"):
            st.error(f"Escalate to **{esc.get('team', 'the owning team')}**. When: {esc.get('when', '')}")
        else:
            st.success(f"Escalation not required right now. {esc.get('when', '')}")

        st.markdown("### 📝 Shareable incident summary")
        st.code(report["incident_summary"], language=None)  # has a built-in copy button
        st.download_button("Download summary (.txt)", report["incident_summary"], file_name="incident_summary.txt")
