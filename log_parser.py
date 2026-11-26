"""
log_parser.py  --  STEP 1 of the pipeline (plain Python, NO AI here).

Job: turn raw log text into structured data and simple statistics.
Why not give raw logs straight to the AI? Because counting and grouping is
something normal code does perfectly, quickly and for free. The AI is then
only used for what code can't do: reasoning about causes and writing advice.
"""
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Optional

# Matches lines like:
# 2026-11-24 10:15:32 ERROR [payment-api] Timeout calling bank gateway
LOG_RE = re.compile(
    r"^(?P<ts>\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?Z?)\s+"
    r"(?P<level>TRACE|DEBUG|INFO|WARN|WARNING|ERROR|FATAL|CRITICAL)\s+"
    r"(?:\[(?P<service>[^\]]+)\]\s+)?"
    r"(?P<msg>.*)$",
    re.IGNORECASE,
)

LEVEL_ALIASES = {"WARNING": "WARN", "CRITICAL": "FATAL"}
SEVERE_LEVELS = {"ERROR", "FATAL"}
PROBLEM_LEVELS = {"WARN", "ERROR", "FATAL"}

# Phrases that usually signal a serious problem (used by the rule-based baseline).
SERIOUS_KEYWORDS = [
    "out of memory", "oomkilled", "connection refused", "service unavailable",
    "connection pool exhausted", "too many connections", "deadlock",
    "certificate expired", "disk full", "no space left", "data corruption",
]


@dataclass
class LogEntry:
    line_no: int
    raw: str
    ts: Optional[str]
    level: str
    service: str
    message: str


def parse_logs(text: str) -> list[LogEntry]:
    """Parse text into entries. Lines that don't match (e.g. stack traces)
    are attached to the previous entry instead of being thrown away."""
    entries: list[LogEntry] = []
    for i, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        m = LOG_RE.match(line.strip())
        if m:
            level = m.group("level").upper()
            level = LEVEL_ALIASES.get(level, level)
            entries.append(LogEntry(
                line_no=i, raw=line.rstrip(), ts=m.group("ts"),
                level=level, service=(m.group("service") or "unknown"),
                message=m.group("msg").strip(),
            ))
        elif entries:  # continuation line, e.g. "    at com.foo.Bar(Bar.java:42)"
            entries[-1].raw += "\n" + line.rstrip()
            entries[-1].message += " | " + line.strip()
        else:  # unparseable line with nothing before it
            entries.append(LogEntry(i, line.rstrip(), None, "INFO", "unknown", line.strip()))
    return entries


def normalize_message(msg: str) -> str:
    """Replace variable parts (ids, numbers, IPs) so that
    'Timeout after 30012 ms for order 8812' and '... 30044 ms for order 9921'
    count as the SAME repeated failure."""
    msg = re.sub(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", "<UUID>", msg, flags=re.I)
    msg = re.sub(r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b", "<IP>", msg)
    msg = re.sub(r"\b0x[0-9a-f]+\b", "<HEX>", msg, flags=re.I)
    msg = re.sub(r"\d+", "<N>", msg)
    return msg[:160]


def summarize(entries: list[LogEntry]) -> dict:
    """Compute statistics: level counts, errors per service, repeated patterns, keywords."""
    level_counts = Counter(e.level for e in entries)
    problems = [e for e in entries if e.level in PROBLEM_LEVELS]
    errors = [e for e in entries if e.level in SEVERE_LEVELS]

    service_errors = Counter(e.service for e in errors)

    groups: dict[str, list[LogEntry]] = defaultdict(list)
    for e in problems:
        groups[normalize_message(e.message)].append(e)
    patterns = []
    for pattern, items in groups.items():
        patterns.append({
            "pattern": pattern,
            "count": len(items),
            "level": Counter(i.level for i in items).most_common(1)[0][0],
            "services": sorted({i.service for i in items}),
            "first_seen": items[0].ts,
            "last_seen": items[-1].ts,
            "example_line_no": items[0].line_no,
        })
    patterns.sort(key=lambda p: p["count"], reverse=True)

    blob = " ".join(e.message.lower() for e in problems)
    keyword_hits = [k for k in SERIOUS_KEYWORDS if k in blob]

    timestamps = [e.ts for e in entries if e.ts]
    return {
        "total_lines": len(entries),
        "level_counts": dict(level_counts),
        "error_count": len(errors),
        "warn_count": level_counts.get("WARN", 0),
        "fatal_count": level_counts.get("FATAL", 0),
        "services_with_errors": dict(service_errors),
        "top_patterns": patterns[:8],
        "serious_keywords": keyword_hits,
        "time_range": [timestamps[0], timestamps[-1]] if timestamps else None,
        "first_error": errors[0].raw.split("\n")[0] if errors else None,
        "last_error": errors[-1].raw.split("\n")[0] if errors else None,
    }


def baseline_severity(stats: dict) -> tuple[str, str]:
    """A simple, explainable RULE-BASED severity. Shown next to the AI's answer
    so a human can compare the two (a cheap sanity check on the AI)."""
    errors = stats["error_count"]
    n_services = len(stats["services_with_errors"])
    serious = stats["serious_keywords"]

    if stats["fatal_count"] > 0:
        return "Critical", f"{stats['fatal_count']} FATAL/CRITICAL entries found."
    if serious and errors >= 10 and n_services >= 2:
        return "Critical", (f"{errors} errors across {n_services} services with serious "
                            f"signals ({', '.join(serious[:3])}).")
    if errors >= 10 or n_services >= 3:
        return "High", f"{errors} errors across {n_services} service(s)."
    if errors >= 3 or stats["warn_count"] >= 10:
        return "Medium", f"{errors} errors and {stats['warn_count']} warnings."
    return "Low", f"Only {errors} errors and {stats['warn_count']} warnings."
