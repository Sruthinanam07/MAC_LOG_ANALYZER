# Mac System Log Analyzer & Health Dashboard

A Python tool that pulls real macOS system logs, stores them in SQLite, analyzes them with SQL queries, and uses Claude AI to generate a prioritized health report with root causes and fix steps. Includes an interactive HTML dashboard.

---

## What It Does

Your Mac generates thousands of system logs every day. This tool:

1. Pulls the last 24 hours of system logs using the macOS `log` command
2. Parses and stores them in a SQLite database
3. Runs SQL analysis to surface error rates, top failing processes, and anomalies
4. Sends a summary to Claude AI, which generates a health report with root causes and recommended actions
5. Generates an HTML dashboard visualizing system health score, error rate, and top error processes

---

## What's Inside

| File | What It Does |
|------|-------------|
| `log_ingester.py` | Pulls Mac logs, parses them, saves to SQLite, runs SQL report, generates AI health report |
| `db_manager.py` | Ask questions about your logs in plain English |
| `dashboard.py` | Reads the database and generates an HTML dashboard |
| `logger.py` | Shared logging module used across all scripts |

---

## Setup

**Requirements**
- macOS (uses the built-in `log` command)
- Python 3.8+
- Anthropic API key — get one at [console.anthropic.com](https://console.anthropic.com)

**Install**

```bash
git clone https://github.com/Sruthinanam07/MAC_LOG_ANALYZER.git
cd MAC_LOG_ANALYZER
python3 -m venv venv
source venv/bin/activate
pip install anthropic python-dotenv
```

**Configure**

```bash
cp .env.example .env
nano .env  # add your Anthropic API key
```

`.env` file:
```
ANTHROPIC_API_KEY=your-api-key-here
```

---

## Usage

**Ingest logs + generate AI health report**
```bash
python3 log_ingester.py
```

This pulls the last 24 hours of system logs, saves them to `mac_logs.db`, prints a SQL report, and generates an AI health report saved to `reports/`.

**Query your logs in plain English**
```bash
python3 db_manager.py
```

Ask anything:
```
which process has the most errors?
show me all Safari errors
is there a pattern in the failures?
is my system healthy?
```

**Generate HTML dashboard**
```bash
python3 dashboard.py
open dashboard.html
```

---

## How the AI Analysis Works

`log_ingester.py` sends a summary to Claude AI — total log counts, error rates, top failing processes, and recent error samples. Claude returns a structured health report with:

- Overall system health assessment
- Root causes per failing process
- Prioritized list of processes to investigate
- Recommended fix steps

The full report is printed to terminal and saved to `reports/health_report_SESSION.txt`.

---

## Example Output

```
MAC SYSTEM LOG REPORT — CURRENT SESSION
============================================================
Log Counts by Level:
  ERROR        -> 363148 entries
  INFO         -> 284279 entries
  WARNING      -> 36349 entries

Top Processes by Error Count:
  imagent                     -> 54895 errors
  com.apple.WebKit.Networking -> 50335 errors
  contactsd                   -> 45438 errors
  runningboardd               -> 44419 errors

AI SYSTEM HEALTH REPORT
============================================================
System Health: DEGRADED — 53% error rate is abnormally high.

Root Causes:
1. imagent — broken Apple ID session causing iMessage crash loop
2. WebKit.Networking — IPv6 resolution failures degrading Safari
3. contactsd — Contacts sync corruption linked to Apple ID issue

Recommended Actions:
1. Sign out and back into Apple ID to reset imagent and contactsd
2. Toggle IPv6 in Network settings to fix WebRTC failures
3. Run: killall imagent contactsd to reset sync daemons
```

---

## Tech Stack

- Python 3
- SQLite
- SQL
- Claude AI (Anthropic API)
- HTML / CSS / JavaScript (dashboard)
- macOS `log` command

---

## License

MIT License — Copyright 2026 Sruthi Nanam

---

## Author

**Sruthi Nanam** — [GitHub](https://github.com/Sruthinanam07) • [LinkedIn](https://linkedin.com/in/sruthinanam)
