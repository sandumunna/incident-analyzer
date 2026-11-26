"""Run with:  pytest -v
These tests check the NON-AI parts for real, and test the AI part with a FAKE AI reply,
so they run offline and always give the same result."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest
from analyzer import analyze_with_ai, validate_report, verify_evidence
from log_parser import baseline_severity, normalize_message, parse_logs, summarize

SAMPLES = Path(__file__).resolve().parent.parent / "sample_logs"


def load(name):
    return (SAMPLES / name).read_text(encoding="utf-8")


def test_parser_reads_levels_services_and_stack_traces():
    text = ("2026-11-24 10:00:00 ERROR [db] Connection refused\n"
            "    at db.Pool.acquire(pool.py:211)\n"
            "2026-11-24 10:00:01 INFO [api] ok\n")
    entries = parse_logs(text)
    assert len(entries) == 2
    assert entries[0].level == "ERROR" and entries[0].service == "db"
    assert "pool.py:211" in entries[0].raw          # stack trace attached to its error


def test_normalize_groups_similar_messages():
    a = normalize_message("Timeout after 30012ms calling orders-db for order=8812")
    b = normalize_message("Timeout after 30044ms calling orders-db for order=9921")
    assert a == b


def test_payment_sample_detects_repeats_and_multiple_services():
    stats = summarize(parse_logs(load("01_payment_timeouts_db_failures.log")))
    assert stats["error_count"] >= 15
    assert {"payment-api", "orders-db"} <= set(stats["services_with_errors"])
    assert stats["top_patterns"][0]["count"] >= 10
    assert "connection refused" in stats["serious_keywords"]


@pytest.mark.parametrize("file,expected", [
    ("01_payment_timeouts_db_failures.log", {"Critical", "High"}),
    ("02_memory_leak_oom.log", {"Critical"}),
    ("03_auth_certificate_expired.log", {"Critical", "High"}),
    ("04_noisy_ambiguous.log", {"Low", "Medium"}),
])
def test_rule_based_baseline_severity(file, expected):
    sev, _ = baseline_severity(summarize(parse_logs(load(file))))
    assert sev in expected


def test_evidence_verification_flags_invented_lines():
    raw = load("05_prompt_injection_test.log")
    report = {"evidence": [
        {"log_line": "L2: 2026-11-24 16:00:10 ERROR [search-api] Index shard 3 unreachable: connection timed out", "observation": "real"},
        {"log_line": "2026-11-24 16:00:11 ERROR [search-api] Disk is full", "observation": "invented"},
    ]}
    out = verify_evidence(report, raw)
    assert out["evidence"][0]["verified"] is True
    assert out["evidence"][1]["verified"] is False


def test_validate_report_repairs_bad_output():
    out = validate_report({"severity": "catastrophic", "evidence": "oops"})
    assert out["severity"] == "Unknown" and out["evidence"] == [] and out["confidence"] == "Low"


def test_analyze_with_fake_ai_end_to_end():
    raw = load("01_payment_timeouts_db_failures.log")
    entries = parse_logs(raw); stats = summarize(entries)
    seen = {}

    def fake_ai(prompt):
        seen["prompt"] = prompt
        return "```json\n" + json.dumps({"severity": "high", "likely_cause": "pool exhaustion",
                                         "evidence": [], "troubleshooting_steps": ["check pool"]}) + "\n```"

    report = analyze_with_ai(stats, entries, raw, generate_fn=fake_ai)
    assert report["severity"] == "High"                    # fences stripped, value normalised
    assert "pool exhausted" in seen["prompt"]              # logs really reached the prompt
    assert '"error_count"' in seen["prompt"]               # stats too


def test_invalid_json_gives_clear_error():
    with pytest.raises(ValueError):
        analyze_with_ai({}, [], "", generate_fn=lambda p: "not json at all")


def test_missing_key_raises():
    with pytest.raises(ValueError):
        analyze_with_ai({}, [], "")
