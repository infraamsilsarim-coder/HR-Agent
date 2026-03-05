import json
import os
import time
from datetime import datetime
from pathlib import Path

from openai import OpenAI
from sqlalchemy import text

from src.orchestra.state import OrchestraState
from src.orchestra import logger as orch_log
from src.database.database import SessionLocal, engine

NODE = "ANALYTICS   "

ANALYTICS_DIR = Path(__file__).resolve().parent.parent.parent.parent / "outputs" / "analytics"
STATE_JSON    = Path(__file__).resolve().parent.parent.parent.parent / "outputs" / "state.json"

_SQL_SYSTEM = """You are a PostgreSQL expert. Given an employee_data table schema and sample rows,
write a single safe SELECT query that answers the user's question.

Table: employee_data
Columns: id (integer), firstname (text), lastname (text), designation (text), salary (float)

Rules:
- Return ONLY the raw SQL query — no markdown, no explanation, no semicolons at the end
- Use only SELECT statements — no INSERT, UPDATE, DELETE, DROP, or any mutation
- Always SELECT * to return complete rows — never select individual columns
- Always use case-insensitive matching for text filters: use ILIKE instead of LIKE, and LOWER() for equality checks (e.g. LOWER(designation) = LOWER('Team Lead'))
- Keep the query simple and correct for PostgreSQL
- If the question is ambiguous, make a reasonable assumption"""

_REPORT_SYSTEM = """You are a professional HR analytics writer at SampleTest Softwarehouse.
Given a user's question, the SQL query that was run, and the result rows,
write a concise professional analytics report in no more than 3 sentences.
Include the key numbers, percentages where relevant, and a brief insight.
Write in plain text — no markdown, no bullet points."""


def _load_state_json() -> dict:
    if STATE_JSON.exists():
        try:
            with open(STATE_JSON, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"offer_letters": [], "analytics": None}


def _save_state_json(data: dict) -> None:
    STATE_JSON.parent.mkdir(parents=True, exist_ok=True)
    with open(STATE_JSON, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def _fetch_all_employee_rows() -> list[dict]:
    with SessionLocal() as db:
        rows = db.execute(text("SELECT * FROM employee_data ORDER BY id")).fetchall()
        return [dict(r._mapping) for r in rows]


def _execute_sql(sql: str) -> list[dict]:
    with engine.connect() as conn:
        result = conn.execute(text(sql))
        return [dict(r._mapping) for r in result.fetchall()]


def analysis_agent_node(state: OrchestraState) -> OrchestraState:
    query = state.get("analytics_query") or ""
    orch_log.log(NODE, f'Query: "{query}"')

    client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

    # ── Fetch all rows for LLM context ───────────────────────────────────────
    orch_log.log(NODE, "Fetching employee_data table")
    all_rows = _fetch_all_employee_rows()
    orch_log.log(NODE, f"Fetched {len(all_rows)} rows")

    rows_sample = json.dumps(all_rows[:2], default=str)

    # ── LLM call 1: generate SQL ──────────────────────────────────────────────
    orch_log.log(NODE, "LLM call 1: SQL generation")
    t0 = time.time()

    sql_resp = client.chat.completions.create(
        model=os.getenv("LLM_CHOICE", "gpt-4.1-mini"),
        messages=[
            {"role": "system", "content": _SQL_SYSTEM},
            {
                "role": "user",
                "content": (
                    f"Sample rows (up to 20):\n{rows_sample}\n\n"
                    f"Total row count: {len(all_rows)}\n\n"
                    f"Question: {query}"
                ),
            },
        ],
        temperature=0,
    )
    sql = sql_resp.choices[0].message.content.strip()
    # Strip any accidental markdown fences
    sql = sql.replace("```sql", "").replace("```", "").strip().rstrip(";")
    state["analytics_sql"] = sql
    orch_log.log(NODE, f"SQL → {sql}")

    # ── Execute SQL ───────────────────────────────────────────────────────────
    try:
        rows = _execute_sql(sql)
        state["analytics_rows"] = rows
        orch_log.log(NODE, f"SQL executed → {len(rows)} row(s) returned  ✓")
    except Exception as exc:
        orch_log.log(NODE, f"SQL execution error: {exc}")
        rows = []
        state["analytics_rows"] = []

    # ── LLM call 2: generate report ───────────────────────────────────────────
    orch_log.log(NODE, "LLM call 2: report generation")
    t1 = time.time()

    report_resp = client.chat.completions.create(
        model=os.getenv("LLM_CHOICE", "gpt-4.1-mini"),
        messages=[
            {"role": "system", "content": _REPORT_SYSTEM},
            {
                "role": "user",
                "content": (
                    f"Question: {query}\n"
                    f"SQL run: {sql}\n"
                    f"Result rows: {json.dumps(rows, default=str)}\n"
                    f"Total employees in DB: {len(all_rows)}\n\n"
                    "Write the analytics report now."
                ),
            },
        ],
        temperature=0.5,
    )
    report = report_resp.choices[0].message.content.strip()
    state["analytics_report"] = report
    orch_log.log(NODE, f"Report generated ({len(report)} chars, {time.time()-t1:.1f}s)  ✓")

    # ── Persist to outputs/analytics/latest.json ─────────────────────────────
    ANALYTICS_DIR.mkdir(parents=True, exist_ok=True)
    latest = {
        "query":   query,
        "sql":     sql,
        "report":  report,
        "data":    rows,
        "created": datetime.now().isoformat(),
    }
    latest_path = ANALYTICS_DIR / "latest.json"
    with open(latest_path, "w", encoding="utf-8") as f:
        json.dump(latest, f, indent=2, default=str)
    orch_log.log(NODE, f"Report written → outputs/analytics/latest.json  ✓")

    # ── Update shared state.json ──────────────────────────────────────────────
    shared = _load_state_json()
    shared["analytics"] = latest
    _save_state_json(shared)

    # ── Build short spoken summary ────────────────────────────────────────────
    first_two = report.split(". ")[:2]
    voice_summary = ". ".join(first_two).strip()
    if not voice_summary.endswith("."):
        voice_summary += "."
    voice_summary += " The full analytics report and data table are available in the Analytics section of the sidebar."

    state["voice_response"] = voice_summary
    return state
