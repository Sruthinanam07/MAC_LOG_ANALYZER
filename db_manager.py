import sqlite3
import os
import anthropic
from dotenv import load_dotenv
from datetime import datetime

load_dotenv()

DB_PATH = "mac_logs.db"

from logger import get_logger
log = get_logger("db_manager")


# ── Get Live DB Schema ────────────────────────────────────────────────────────
def get_db_structure():
    if not os.path.exists(DB_PATH):
        return "Database does not exist yet. Run log_ingester.py first."

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    structure = []

    cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
    tables = [r[0] for r in cursor.fetchall()]

    for table in tables:
        cursor.execute(f"PRAGMA table_info({table})")
        columns = cursor.fetchall()
        col_info = ", ".join([f"{c[1]} ({c[2]})" for c in columns])
        structure.append(f"Table '{table}': {col_info}")

        cursor.execute(f"SELECT COUNT(*) FROM {table}")
        count = cursor.fetchone()[0]
        structure.append(f"  Row count: {count}")

        cursor.execute(f"SELECT * FROM {table} LIMIT 2")
        rows = cursor.fetchall()
        if rows:
            structure.append(f"  Sample rows: {rows}")

    conn.close()
    return "\n".join(structure)


# ── Handle DB Change ──────────────────────────────────────────────────────────
def handle_db_change(sql, client, conversation_history):
    print(f"\n  SQL to execute:\n  {sql}")
    confirm = input("\n  Apply this change? (yes/no): ").strip().lower()

    if confirm != "yes":
        print("  Cancelled.")
        log.info("DB change cancelled by user")
        return

    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute(sql)
        conn.commit()
        conn.close()
        print("  Done.")
        log.info(f"DB change applied: {sql[:80]}")
    except Exception as e:
        log.error(f"DB change failed: {e}")
        print(f"  Error: {e}")
        print("  Asking Claude to fix it...")

        fix_prompt = f"This SQL failed: {sql}\nError: {e}\nWrite corrected SQL only, no explanation."
        conversation_history.append({"role": "user", "content": fix_prompt})
        response = client.messages.create(
            model="claude-opus-4-6",
            max_tokens=500,
            messages=conversation_history
        )
        fixed_sql = response.content[0].text.strip()
        conversation_history.append({"role": "assistant", "content": fixed_sql})
        handle_db_change(fixed_sql, client, conversation_history)


# ── Handle Analysis ───────────────────────────────────────────────────────────
def handle_analysis(sql, client, conversation_history):
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute(sql)
        rows = cursor.fetchall()
        conn.close()

        if not rows:
            print("\n  No results found.")
            return

        data_str = "\n".join([str(r) for r in rows[:50]])

        analysis_prompt = f"Here is the query result:\n{data_str}\n\nAnalyze this and give a clear, concise summary of what it means about the system health."
        conversation_history.append({"role": "user", "content": analysis_prompt})
        response = client.messages.create(
            model="claude-opus-4-6",
            max_tokens=800,
            messages=conversation_history
        )
        answer = response.content[0].text.strip()
        conversation_history.append({"role": "assistant", "content": answer})

        print(f"\n  {answer}")
        log.info("Analysis complete")

    except Exception as e:
        log.error(f"Analysis query failed: {e}")
        print(f"  Query error: {e}")


# ── Show Tables ───────────────────────────────────────────────────────────────
def show_table(table_name, limit=20):
    if not os.path.exists(DB_PATH):
        print("  Database not found. Run log_ingester.py first.")
        return
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    try:
        cursor.execute(f"SELECT * FROM {table_name} ORDER BY id DESC LIMIT {limit}")
        rows = cursor.fetchall()
        cursor.execute(f"PRAGMA table_info({table_name})")
        cols = [c[1] for c in cursor.fetchall()]
        print(f"\n  {table_name} (last {limit} rows):")
        print(f"  {' | '.join(cols)}")
        print("  " + "-" * 80)
        for row in rows:
            print(f"  {' | '.join([str(v)[:30] for v in row])}")
    except Exception as e:
        print(f"  Error: {e}")
    conn.close()


# ── Main Chat Loop ────────────────────────────────────────────────────────────
def main():
    client = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))
    conversation_history = []

    print("\nMac Log Database Manager")
    print("=" * 60)
    print("Ask anything about your logs in plain English.")
    print("Commands: show logs | show sessions | show reports | clear | exit")
    print("=" * 60)

    if not os.path.exists(DB_PATH):
        print("\n  Database not found. Run log_ingester.py first.\n")
        return

    while True:
        user_input = input("\nYou -> ").strip()

        if not user_input:
            continue

        if user_input.lower() == "exit":
            print("Goodbye.")
            break

        if user_input.lower() == "clear":
            os.system("clear")
            continue

        if user_input.lower() in ("show logs", "show"):
            show_table("logs")
            continue

        if user_input.lower() == "show sessions":
            show_table("sessions")
            continue

        if user_input.lower() == "show reports":
            show_table("ai_reports")
            continue

        # Build system prompt with live DB structure
        db_structure = get_db_structure()
        system_prompt = f"""You are an expert database manager for a Mac system log analyzer.

Current database structure:
{db_structure}

When the user asks a question, respond with one of these formats:

TYPE: ANALYSIS
SQL: <sql query to fetch the data needed>

TYPE: DB_CHANGE
SQL: <sql to modify the database>

TYPE: ANSWER
TEXT: <direct answer if no SQL needed>

Rules:
- Always filter by the most recent session_id unless the user asks for all sessions
- For log analysis questions, query the logs table
- Keep SQL simple and correct for SQLite
- Never guess — only use columns that exist in the schema above"""

        conversation_history.append({"role": "user", "content": user_input})

        try:
            response = client.messages.create(
                model="claude-opus-4-6",
                max_tokens=800,
                system=system_prompt,
                messages=conversation_history
            )
            reply = response.content[0].text.strip()
            conversation_history.append({"role": "assistant", "content": reply})

            log.debug(f"Claude response: {reply[:100]}")

            if "TYPE: DB_CHANGE" in reply:
                sql_match = reply.split("SQL:")[-1].strip()
                handle_db_change(sql_match, client, conversation_history)

            elif "TYPE: ANALYSIS" in reply:
                sql_match = reply.split("SQL:")[-1].strip()
                handle_analysis(sql_match, client, conversation_history)

            elif "TYPE: ANSWER" in reply:
                answer = reply.split("TEXT:")[-1].strip()
                print(f"\n  {answer}")

            else:
                print(f"\n  {reply}")

        except Exception as e:
            log.error(f"Claude API error: {e}")
            print(f"  Error: {e}")


if __name__ == "__main__":
    main()
