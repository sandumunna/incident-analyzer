# 🚨 AI-Powered Incident Analyzer

A small web tool that helps a support engineer triage an application incident. Paste or upload logs and get: a summary of key errors and repeated patterns, a likely cause (evidence kept separate from assumptions), a severity rating with reasoning, troubleshooting steps, escalation guidance, and a shareable incident summary.

> Uses **sample / simulated data only**. No production systems are accessed.

## Setup (5 minutes)

1. Install Python 3.10+ and open a terminal in this folder.
2. (Recommended) create a virtual environment:
   - Windows: `python -m venv venv` then `venv\Scripts\activate`
   - Mac/Linux: `python3 -m venv venv` then `source venv/bin/activate`
3. Install dependencies: `pip install -r requirements.txt`
4. Get a free Gemini API key at https://aistudio.google.com/app/apikey
5. Copy `.env.example` to `.env` and paste your key (or paste it into the app sidebar).
6. Run: `streamlit run app.py` (opens http://localhost:8501)
7. Run tests (offline, no key needed): `pytest -v`

If the default model is unavailable on your free tier, change the **Model** field in the sidebar or `GEMINI_MODEL` in `.env` (see https://ai.google.dev/gemini-api/docs/models).

## Approach

```
Logs (paste/upload/sample)
   │
   ▼
[1] log_parser.py  – plain Python: parse lines, attach stack traces, count levels,
   │                  group repeated errors, per-service stats, rule-based baseline severity
   ▼
[2] analyzer.py    – builds a prompt (stats + condensed log lines) → Google Gemini → JSON report
   ▼
[3] analyzer.py    – validates the JSON, then CHECKS that every quoted "evidence" line really exists in the logs
   ▼
[4] app.py         – Streamlit UI: stats, charts, severity badge, evidence/assumptions, steps, escalation, summary
```

**Why a hybrid (code + AI)?** Counting and grouping is deterministic, so code does it (reliable, free, fast). The AI is used for what code cannot do well: reasoning about likely causes, judging impact, and writing clear recommendations and summaries.

### Design choices that address the brief

| Requirement | How it is handled |
|---|---|
| Distinguish evidence from assumptions | Separate JSON fields `evidence` and `assumptions`; shown in separate UI columns. Prompt forbids presenting guesses as facts. |
| Don't invent facts | Prompt rules + **evidence verification**: each quoted log line is string-matched against the input and marked 🟢 verified / 🔴 not found. |
| Severity with reasoning | Defined scale in the prompt; AI explains reason. A separate **rule-based baseline** is shown, and a warning appears if AI and rules disagree. |
| Uncertainty | AI must give a confidence level and list `missing_information`. |
| Practical steps + escalation | Ordered steps, plus whether to escalate, to which team, and when. |
| Shareable summary | Plain-text summary with copy button and `.txt` download. |
| Untrusted input | Logs are treated as data; prompt tells the model to ignore instructions inside logs (tested with `05_prompt_injection_test.log`). |

## AI tools / models used
- **Runtime model:** Google Gemini via the `google-genai` Python SDK (free tier). Low temperature (0.2) and JSON output mode for consistency.
- **Development:** AI coding assistance (Claude) was used to help write and structure the code. *(Edit this section to describe your own contribution honestly: what you designed, changed, tested and understood.)*

## Assumptions
- Logs follow a common format: `YYYY-MM-DD HH:MM:SS LEVEL [service] message`. Other lines are attached to the previous entry (e.g. stack traces).
- Only a sample/simulated dataset is analysed; severity definitions are generic and should be adapted to a real organisation's policy.
- The user supplies their own Gemini API key.

## Testing
- `pytest -v`: 12 automated tests covering the parser, message grouping, baseline severity on 4 sample incidents, evidence verification (catches an invented line), report validation, and the full pipeline with a fake AI reply.
- Manual tests with the 5 sample logs in `sample_logs/`: payment timeouts + DB failures (from the brief), memory leak/OOM, expired certificate, noisy/ambiguous log (should NOT be rated Critical), and a prompt-injection attempt.
- *(Add your own results table here after running each sample with the real model: expected vs actual severity, any wrong or odd outputs.)*

## Limitations
- AI output is non-deterministic and can still be wrong; it is decision support, not a replacement for an engineer.
- Evidence verification checks that a line *exists*, not that the AI *interpreted it correctly*.
- Only one log format is parsed natively; very large logs are condensed (WARN/ERROR/FATAL prioritised), so context from INFO lines may be lost.
- Rule-based baseline is a simple heuristic with arbitrary thresholds.
- Free-tier limits: rate limits and data-use terms apply, so do not paste real or sensitive logs.
- No authentication, persistence, or multi-incident correlation.

## Possible improvements
Support more log formats (JSON logs), correlate with metrics/deploy events, a runbook knowledge base (RAG, as in Assignment 3), feedback buttons to measure accuracy, role-based access and redaction of sensitive data.
