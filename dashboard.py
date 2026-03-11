import sqlite3
import os
from datetime import datetime

DB_PATH = "mac_logs.db"
OUTPUT_PATH = "dashboard.html"


def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def fetch_summary(conn):
    row = conn.execute("""
        SELECT
            COUNT(*) as total,
            SUM(CASE WHEN level = 'ERROR' THEN 1 ELSE 0 END) as errors
        FROM logs
    """).fetchone()
    return dict(row)


def fetch_top_processes(conn, limit=10):
    rows = conn.execute("""
        SELECT process, COUNT(*) as error_count
        FROM logs
        WHERE level = 'ERROR'
        GROUP BY process
        ORDER BY error_count DESC
        LIMIT ?
    """, (limit,)).fetchall()
    return [dict(r) for r in rows]


def fetch_latest_ai_report(conn):
    row = conn.execute("""
        SELECT report, generated_at FROM ai_reports
        ORDER BY id DESC LIMIT 1
    """).fetchone()
    if row:
        return dict(row)
    return None


def build_html(summary, top_processes, ai_report):
    generated_at = datetime.now().strftime("%B %d, %Y at %I:%M %p")
    error_rate = round((summary["errors"] / summary["total"]) * 100, 1) if summary["total"] else 0

    health_label = "HEALTHY" if error_rate < 10 else ("DEGRADED" if error_rate < 40 else "CRITICAL")
    health_color = "#00ff88" if health_label == "HEALTHY" else ("#ffaa00" if health_label == "DEGRADED" else "#ff4444")
    health_bg = "rgba(0,255,136,0.07)" if health_label == "HEALTHY" else ("rgba(255,170,0,0.07)" if health_label == "DEGRADED" else "rgba(255,68,68,0.07)")

    max_errors = top_processes[0]["error_count"] if top_processes else 1
    bars_html = ""
    for p in top_processes:
        pct = round((p["error_count"] / max_errors) * 100)
        bars_html += f"""
        <div class="bar-row">
            <div class="bar-label">{p['process']}</div>
            <div class="bar-track">
                <div class="bar-fill" style="--target-width:{pct}%"></div>
            </div>
            <div class="bar-count">{p['error_count']:,}</div>
        </div>"""

    if ai_report:
        report_text = ai_report["report"].replace("<", "&lt;").replace(">", "&gt;")
        report_time = ai_report['generated_at'][:19] if ai_report['generated_at'] else ''
        ai_section = f"""
        <section class="card">
            <div class="card-header">
                <span class="dot"></span>
                <h2>AI Health Report</h2>
                <span class="meta">{report_time}</span>
            </div>
            <pre class="ai-text">{report_text}</pre>
        </section>"""
    else:
        ai_section = """
        <section class="card">
            <div class="card-header">
                <span class="dot"></span>
                <h2>AI Health Report</h2>
            </div>
            <p class="empty">No report yet. Run log_ingester.py to generate one.</p>
        </section>"""

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Mac System Health Dashboard</title>
<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;600&family=IBM+Plex+Sans:wght@300;400;500&display=swap" rel="stylesheet">
<style>
  *, *::before, *::after {{ box-sizing: border-box; margin: 0; padding: 0; }}

  :root {{
    --bg: #080810;
    --surface: #0f0f1a;
    --surface2: #15151f;
    --border: #1e1e2e;
    --accent: #00e5ff;
    --red: #ff4455;
    --text: #d0d0e0;
    --text-dim: #606070;
    --mono: 'IBM Plex Mono', monospace;
    --sans: 'IBM Plex Sans', sans-serif;
    --health: {health_color};
    --health-bg: {health_bg};
  }}

  body {{ background: var(--bg); color: var(--text); font-family: var(--sans); min-height: 100vh; }}

  header {{
    padding: 20px 48px;
    border-bottom: 1px solid var(--border);
    display: flex;
    align-items: center;
    justify-content: space-between;
    position: sticky; top: 0;
    background: rgba(8,8,16,0.92);
    backdrop-filter: blur(16px);
    z-index: 10;
  }}

  .brand {{ font-family: var(--mono); font-size: 12px; letter-spacing: 0.18em; text-transform: uppercase; color: var(--accent); }}
  .gen-time {{ font-family: var(--mono); font-size: 11px; color: var(--text-dim); }}

  main {{ max-width: 1100px; margin: 0 auto; padding: 48px 48px 100px; }}

  .page-label {{ font-family: var(--mono); font-size: 10px; letter-spacing: 0.25em; text-transform: uppercase; color: var(--text-dim); margin-bottom: 6px; }}

  h1 {{ font-size: 32px; font-weight: 300; letter-spacing: -0.02em; margin-bottom: 48px; }}
  h1 b {{ font-weight: 500; color: var(--accent); }}

  .top-row {{ display: grid; grid-template-columns: 1fr 1fr; gap: 20px; margin-bottom: 20px; }}

  .health-card {{
    background: var(--health-bg);
    border: 1px solid var(--health);
    border-radius: 14px; padding: 32px;
    display: flex; flex-direction: column; gap: 12px;
  }}

  .health-label-sm {{ font-family: var(--mono); font-size: 10px; letter-spacing: 0.2em; text-transform: uppercase; color: var(--text-dim); }}

  .health-status {{
    font-family: var(--mono); font-size: 28px; font-weight: 600;
    color: var(--health); display: flex; align-items: center; gap: 12px;
  }}

  .pulse {{
    width: 10px; height: 10px; border-radius: 50%; background: var(--health);
    animation: blink 2s ease-in-out infinite;
  }}

  @keyframes blink {{
    0%, 100% {{ opacity: 1; box-shadow: 0 0 8px var(--health); }}
    50% {{ opacity: 0.3; box-shadow: none; }}
  }}

  .health-sub {{ font-size: 13px; color: var(--text-dim); line-height: 1.5; }}

  .rate-card {{
    background: var(--surface); border: 1px solid var(--border);
    border-radius: 14px; padding: 32px;
    display: flex; flex-direction: column; justify-content: center; gap: 10px;
  }}

  .rate-number {{ font-family: var(--mono); font-size: 56px; font-weight: 600; color: var(--red); line-height: 1; letter-spacing: -0.03em; }}
  .rate-label {{ font-family: var(--mono); font-size: 10px; letter-spacing: 0.2em; text-transform: uppercase; color: var(--text-dim); }}
  .rate-sub {{ font-size: 13px; color: var(--text-dim); }}

  .card {{ background: var(--surface); border: 1px solid var(--border); border-radius: 14px; overflow: hidden; margin-bottom: 20px; }}

  .card-header {{
    display: flex; align-items: center; gap: 10px;
    padding: 16px 24px; border-bottom: 1px solid var(--border);
    background: var(--surface2);
  }}

  .dot {{ width: 6px; height: 6px; border-radius: 50%; background: var(--accent); flex-shrink: 0; }}

  .card-header h2 {{
    font-family: var(--mono); font-size: 11px; letter-spacing: 0.15em;
    text-transform: uppercase; font-weight: 600; color: var(--text); flex: 1;
  }}

  .meta {{ font-family: var(--mono); font-size: 10px; color: var(--text-dim); }}

  .bars {{ padding: 24px; }}

  .bar-row {{ display: grid; grid-template-columns: 200px 1fr 64px; align-items: center; gap: 14px; margin-bottom: 14px; }}
  .bar-row:last-child {{ margin-bottom: 0; }}

  .bar-label {{ font-family: var(--mono); font-size: 11px; color: var(--text-dim); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}

  .bar-track {{ background: var(--surface2); border-radius: 4px; height: 6px; overflow: hidden; }}

  .bar-fill {{
    height: 100%; width: 0;
    background: linear-gradient(90deg, #7c3aed, var(--accent));
    border-radius: 4px;
    animation: grow 1.4s cubic-bezier(0.4,0,0.2,1) forwards;
  }}

  @keyframes grow {{ to {{ width: var(--target-width); }} }}

  .bar-count {{ font-family: var(--mono); font-size: 11px; color: var(--text); text-align: right; }}

  .ai-text {{
    padding: 24px; font-family: var(--mono); font-size: 12px; line-height: 1.9;
    color: var(--text-dim); white-space: pre-wrap; word-break: break-word;
    max-height: 520px; overflow-y: auto;
  }}

  .ai-text::-webkit-scrollbar {{ width: 3px; }}
  .ai-text::-webkit-scrollbar-thumb {{ background: var(--border); border-radius: 2px; }}

  .empty {{ padding: 24px; font-size: 13px; color: var(--text-dim); font-style: italic; }}

  main > * {{ animation: fadeUp 0.5s ease both; }}
  @keyframes fadeUp {{ from {{ opacity: 0; transform: translateY(12px); }} to {{ opacity: 1; transform: translateY(0); }} }}

  @media (max-width: 700px) {{
    .top-row {{ grid-template-columns: 1fr; }}
    main {{ padding: 32px 20px 60px; }}
    header {{ padding: 16px 20px; }}
  }}
</style>
</head>
<body>

<header>
  <div class="brand">Mac System Health</div>
  <div class="gen-time">{generated_at}</div>
</header>

<main>
  <div class="page-label">System Diagnostics</div>
  <h1>Mac System <b>Health Dashboard</b></h1>

  <div class="top-row">
    <div class="health-card">
      <div class="health-label-sm">Overall System Health</div>
      <div class="health-status">
        <span class="pulse"></span>
        {health_label}
      </div>
      <div class="health-sub">
        Based on {summary['total']:,} log entries analyzed.
        {"System is operating normally." if health_label == "HEALTHY" else "Multiple subsystems are reporting failures." if health_label == "DEGRADED" else "Critical failures detected across core services."}
      </div>
    </div>

    <div class="rate-card">
      <div class="rate-label">Error Rate</div>
      <div class="rate-number">{error_rate}%</div>
      <div class="rate-sub">{summary['errors']:,} errors out of {summary['total']:,} total logs</div>
      <div class="rate-sub" style="margin-top:4px">Healthy systems are typically under 5%</div>
    </div>
  </div>

  <div class="card">
    <div class="card-header">
      <span class="dot"></span>
      <h2>Top Error-Producing Processes</h2>
      <span class="meta">ranked by error count</span>
    </div>
    <div class="bars">
      {bars_html}
    </div>
  </div>

  {ai_section}

</main>
</body>
</html>"""


def main():
    if not os.path.exists(DB_PATH):
        print(f"Database not found: {DB_PATH}")
        print("Run log_ingester.py first to populate the database.")
        return

    print("Mac Log Dashboard Generator")
    print("=" * 40)
    print("Reading from mac_logs.db...")

    conn = get_db_connection()
    summary = fetch_summary(conn)
    top_processes = fetch_top_processes(conn)
    ai_report = fetch_latest_ai_report(conn)
    conn.close()

    error_rate = round((summary["errors"] / summary["total"]) * 100, 1) if summary["total"] else 0
    print(f"Total logs  : {summary['total']:,}")
    print(f"Errors      : {summary['errors']:,}")
    print(f"Error rate  : {error_rate}%")
    print("Generating dashboard...")

    html = build_html(summary, top_processes, ai_report)

    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        f.write(html)

    print(f"Done. Dashboard saved to: {OUTPUT_PATH}")
    print(f"Open it: open {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
