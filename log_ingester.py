import subprocess
import sqlite3
import re
import os
from datetime import datetime, timedelta
from dotenv import load_dotenv
import anthropic

load_dotenv()

DB_PATH = "mac_logs.db"
SESSION_ID = datetime.now().strftime("%Y%m%d_%H%M%S")
DAYS_BACK = 7

# ── Logging ──────────────────────────────────────────────────────────────────
from logger import get_logger
log = get_logger("log_ingester")


# ── Database Setup ────────────────────────────────────────────────────────────
def setup_database():
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT,
            timestamp TEXT,
            level TEXT,
            process TEXT,
            category TEXT,
            message TEXT,
            ingested_at TEXT
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS sessions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT,
            total_logs INTEGER,
            error_count INTEGER,
            warning_count INTEGER,
            fault_count INTEGER,
            info_count INTEGER,
            start_time TEXT,
            end_time TEXT
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS ai_reports (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT,
            report TEXT,
            generated_at TEXT
        )
    """)

    conn.commit()
    conn.close()
    log.info("Database setup complete")


# ── Pull Logs from Mac ────────────────────────────────────────────────────────
def pull_mac_logs():
    log.info(f"Pulling last {DAYS_BACK} days of Mac system logs...")

    start_date = (datetime.now() - timedelta(days=DAYS_BACK)).strftime("%Y-%m-%d %H:%M:%S")

    cmd = [
        "log", "show",
        "--start", start_date,
        "--style", "syslog",
        "--predicate", "messageType IN {16, 17}",  # Error and Fault only — fast
        "--last", "24h"                             # Last 24 hours — much faster than 7 days
    ]

    try:
        log.info("Running macOS log command — this may take 10-30 seconds...")
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        lines = result.stdout.strip().split("\n")
        log.info(f"Raw lines fetched: {len(lines)}")
        return lines
    except subprocess.TimeoutExpired:
        log.error("Log command timed out — trying smaller window")
        return []
    except Exception as e:
        log.error(f"Failed to pull logs: {e}")
        return []


# ── Parse Log Lines ───────────────────────────────────────────────────────────
def parse_log_line(line):
    # macOS Ventura actual format:
    # 2026-03-04 00:01:54.813953-0600  localhost containermanagerd[597]: (Category) message
    pattern = r'^(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}\.\d+[+-]\d{4})\s+\S+\s+([\w\.\-]+)\[(\d+)\]:\s+(.+)$'
    m = re.match(pattern, line)
    if m:
        timestamp, process, pid, rest = m.groups()

        # Extract category if present e.g. (ContainerManagerCommon)
        category_match = re.match(r'^\(([^)]+)\)\s+(.+)$', rest)
        if category_match:
            category = category_match.group(1)
            message = category_match.group(2)
        else:
            category = process
            message = rest

        # Infer level from message content
        msg_lower = message.lower()
        if any(w in msg_lower for w in ["error", "failed", "failure", "crash", "fault", "exception", "fatal"]):
            level = "ERROR"
        elif any(w in msg_lower for w in ["warn", "warning", "deprecated", "invalid", "unable"]):
            level = "WARNING"
        else:
            level = "INFO"

        return {
            "timestamp": timestamp.strip(),
            "level": level,
            "process": process,
            "category": category,
            "message": message.strip()
        }

    return None


# ── Save to Database ──────────────────────────────────────────────────────────
def save_logs(parsed_logs):
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    ingested_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    count = 0

    for entry in parsed_logs:
        cursor.execute("""
            INSERT INTO logs (session_id, timestamp, level, process, category, message, ingested_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            SESSION_ID,
            entry["timestamp"],
            entry["level"],
            entry["process"],
            entry["category"],
            entry["message"],
            ingested_at
        ))
        count += 1

    conn.commit()
    conn.close()
    log.info(f"Saved {count} log entries to database")
    return count


# ── SQL Analysis ──────────────────────────────────────────────────────────────
def run_sql_analysis():
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    print("\n" + "=" * 60)
    print("  MAC SYSTEM LOG REPORT — CURRENT SESSION")
    print("=" * 60)

    # Total counts by level
    print("\nLog Counts by Level:")
    cursor.execute("""
        SELECT level, COUNT(*) as count
        FROM logs WHERE session_id = ?
        GROUP BY level ORDER BY count DESC
    """, (SESSION_ID,))
    for row in cursor.fetchall():
        print(f"  {row[0]:<12} -> {row[1]} entries")

    # Top 10 processes with most errors
    print("\nTop Processes by Error Count:")
    cursor.execute("""
        SELECT process, COUNT(*) as count
        FROM logs WHERE session_id = ? AND level IN ('ERROR', 'FAULT')
        GROUP BY process ORDER BY count DESC LIMIT 10
    """, (SESSION_ID,))
    rows = cursor.fetchall()
    if rows:
        for row in rows:
            print(f"  {row[0]:<30} -> {row[1]} errors")
    else:
        print("  No errors found")

    # Busiest hours
    print("\nBusiest Hours (by log volume):")
    cursor.execute("""
        SELECT substr(timestamp, 1, 13) as hour, COUNT(*) as count
        FROM logs WHERE session_id = ?
        GROUP BY hour ORDER BY count DESC LIMIT 5
    """, (SESSION_ID,))
    for row in cursor.fetchall():
        print(f"  {row[0]}  -> {row[1]} log entries")

    # Recent errors
    print("\nMost Recent Errors:")
    cursor.execute("""
        SELECT timestamp, process, message
        FROM logs WHERE session_id = ? AND level IN ('ERROR', 'FAULT')
        ORDER BY timestamp DESC LIMIT 5
    """, (SESSION_ID,))
    rows = cursor.fetchall()
    if rows:
        for row in rows:
            print(f"  [{row[0]}] {row[1]}: {row[2][:80]}")
    else:
        print("  No errors found")

    # Anomaly detection — processes with sudden spike
    print("\nProcesses with Repeated Failures (5+ errors):")
    cursor.execute("""
        SELECT process, COUNT(*) as count
        FROM logs WHERE session_id = ? AND level IN ('ERROR', 'FAULT', 'WARNING')
        GROUP BY process HAVING count >= 5
        ORDER BY count DESC
    """, (SESSION_ID,))
    rows = cursor.fetchall()
    if rows:
        for row in rows:
            print(f"  {row[0]:<30} -> {row[1]} failures — investigate")
    else:
        print("  No repeated failures detected — system looks healthy")

    conn.close()


# ── AI Health Report ──────────────────────────────────────────────────────────
def generate_ai_report(total, error_count, warning_count, fault_count, top_errors, recent_errors):
    client = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))

    error_pct = round((error_count / total * 100), 1) if total > 0 else 0

    prompt = f"""You are a senior system reliability engineer analyzing Mac system logs.

Stats (last 24 hours):
- Total entries: {total}
- Errors: {error_count} ({error_pct}%)
- Warnings: {warning_count}
- Faults: {fault_count}

Top 10 processes by error count:
{top_errors}

5 most recent error messages:
{recent_errors}

Provide a concise report with exactly these 5 sections:
1. System Health: HEALTHY / DEGRADED / CRITICAL (one line verdict)
2. Root Causes: top 3 issues and why they are happening
3. Critical Processes: which 2-3 need immediate attention
4. Recommended Actions: 3-4 specific steps to take
5. Patterns to Watch: any anomalies or trends

Keep it under 300 words. Be direct and actionable."""

    log.info("Sending summary to Claude AI for health report...")
    response = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=600,
        messages=[{"role": "user", "content": prompt}]
    )

    report = response.content[0].text

    # Save report to database
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO ai_reports (session_id, report, generated_at)
        VALUES (?, ?, ?)
    """, (SESSION_ID, report, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
    conn.commit()
    conn.close()

    return report


# ── Save Text Report ──────────────────────────────────────────────────────────
def save_text_report(report):
    os.makedirs("reports", exist_ok=True)
    filename = f"reports/health_report_{SESSION_ID}.txt"
    with open(filename, "w") as f:
        f.write(f"MAC SYSTEM HEALTH REPORT\n")
        f.write(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write(f"Session: {SESSION_ID}\n")
        f.write("=" * 60 + "\n\n")
        f.write(report)
    log.info(f"Report saved to {filename}")
    print(f"\n  Report saved to: {filename}")


# ── Main ──────────────────────────────────────────────────────────────────────
def main():
    print("\nMac System Log Analyzer")
    print("=" * 60)

    setup_database()

    # Pull logs
    raw_lines = pull_mac_logs()

    if not raw_lines:
        log.warning("No logs fetched — check permissions or try: sudo python3 log_ingester.py")
        print("\nNo logs fetched. Try running with sudo:")
        print("  sudo python3 log_ingester.py")
        return

    # Parse
    log.info("Parsing log entries...")
    parsed = []
    for line in raw_lines:
        entry = parse_log_line(line)
        if entry:
            parsed.append(entry)

    log.info(f"Successfully parsed {len(parsed)} out of {len(raw_lines)} lines")

    if not parsed:
        log.warning("No log lines matched the parser — raw sample:")
        for line in raw_lines[:5]:
            print(f"  {line}")
        return

    # Save to DB
    total = save_logs(parsed)

    # Count by level
    error_count = sum(1 for e in parsed if e["level"] in ("ERROR",))
    fault_count = sum(1 for e in parsed if e["level"] in ("FAULT",))
    warning_count = sum(1 for e in parsed if e["level"] in ("WARNING",))

    # Save session summary
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO sessions (session_id, total_logs, error_count, warning_count, fault_count, info_count, start_time, end_time)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        SESSION_ID, total, error_count, warning_count, fault_count,
        total - error_count - fault_count - warning_count,
        datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    ))
    conn.commit()

    # Top 10 error processes for AI
    cursor.execute("""
        SELECT process, COUNT(*) as count
        FROM logs WHERE session_id = ? AND level IN ('ERROR', 'FAULT')
        GROUP BY process ORDER BY count DESC LIMIT 10
    """, (SESSION_ID,))
    top_errors = "\n".join([f"  {r[0]}: {r[1]} errors" for r in cursor.fetchall()]) or "None"

    # 5 most recent error messages for AI
    cursor.execute("""
        SELECT process, message
        FROM logs WHERE session_id = ? AND level IN ('ERROR', 'FAULT')
        ORDER BY timestamp DESC LIMIT 5
    """, (SESSION_ID,))
    recent_errors = "\n".join([f"  [{r[0]}] {r[1][:100]}" for r in cursor.fetchall()]) or "None"
    conn.close()

    # SQL report
    run_sql_analysis()

    # AI report
    print("\n" + "=" * 60)
    print("  AI SYSTEM HEALTH REPORT")
    print("=" * 60)
    report = generate_ai_report(total, error_count, warning_count, fault_count, top_errors, recent_errors)
    print(report)

    # Save text report
    save_text_report(report)

    print("\n" + "=" * 60)
    print(f"  Done. {total} logs saved to mac_logs.db")
    print(f"  Run python3 db_manager.py to query your logs")
    print("=" * 60)


if __name__ == "__main__":
    main()
