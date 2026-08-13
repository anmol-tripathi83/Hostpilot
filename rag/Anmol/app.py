import json
import os
import re
import sqlite3
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

from typing import Any


from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

try:
    from google import genai
    from google.genai import types
except ImportError:
    genai = None
    types = None

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "hospilot.db"
MODEL = os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

app = FastAPI(title="Ask Hospilot — RAG / Text-to-SQL")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

class Question(BaseModel):
    question: str

TABLES = {
    "beds": """
TABLE beds(
 id TEXT, branch_id TEXT, ward TEXT, bed_number TEXT, room_type TEXT,
 status TEXT, is_active INTEGER, synced_at TEXT, ventilation TEXT,
 room_sharing TEXT, proximity INTEGER, floor INTEGER, wing TEXT,
 natural_light INTEGER, noise_level TEXT, features TEXT
)
Meaning: hospital bed inventory and current status.
""",
    "staff_roster": """
TABLE staff_roster(
 id TEXT, area TEXT, area_label TEXT, role TEXT, shift TEXT,
 headcount INTEGER, assigned_load INTEGER, load_per_staff INTEGER,
 branch_id TEXT, synced_at TEXT
)
Meaning: staffing/headcount and assigned workload by area and shift.
""",
    "departments": """
TABLE departments(
 id TEXT, name TEXT, type TEXT, synced_at TEXT,
 capacity INTEGER, target_occupancy_pct INTEGER
)
Meaning: hospital departments and capacity targets.
""",
    "ipd_admissions": """
TABLE ipd_admissions(
 id TEXT, patient_token TEXT, bed_id TEXT, department_id TEXT,
 admitted_at TEXT, expected_discharge_at TEXT, status TEXT,
 synced_at TEXT, discharge_ready INTEGER, discharge_blocked_reason TEXT,
 transfer_pending INTEGER
)
Meaning: inpatient admissions linked to beds.
""",
    "supplies": """
TABLE supplies(
 id TEXT, item_code TEXT, item_name TEXT, category TEXT,
 current_stock REAL, min_stock REAL, unit TEXT, unit_cost REAL,
 last_ordered_at TEXT, last_received_at TEXT, synced_at TEXT
)
Meaning: supply inventory and reorder thresholds.
""",
    "daily_collections": """
TABLE daily_collections(
 id TEXT, org_id TEXT, collection_date TEXT, cash_total REAL,
 upi_total REAL, card_total REAL, bank_transfer_total REAL,
 cheque_total REAL, total_collection REAL, invoice_count INTEGER,
 payment_count INTEGER, is_reconciled INTEGER, reconciled_by TEXT,
 reconciled_at TEXT, variance REAL, created_at TEXT, updated_at TEXT,
 synced_at TEXT
)
Meaning: daily financial collections.
""",
}

UNSUPPORTED_HINTS = [
    "satisfaction", "rating", "patient satisfaction", "survey", "feedback score",
    "mortality", "readmission rate", "length of stay", "temperature average"
]

def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def retrieve_schema(question: str) -> str:
    q = question.lower()
    keyword_map = {
                "beds": """
        TABLE beds(
        id TEXT, branch_id TEXT, ward TEXT, bed_number TEXT, room_type TEXT,
        status TEXT, is_active INTEGER, synced_at TEXT, ventilation TEXT,
        room_sharing TEXT, proximity INTEGER, floor INTEGER, wing TEXT,
        natural_light INTEGER, noise_level TEXT, features TEXT
        )

        Meaning:
        Hospital bed inventory and current bed status.

        Important known categorical values in the demonstration dataset:
        - status: Available, Occupied, Reserved, Dirty
        - ward: Cardiology, Emergency, General Ward, ICU, Orthopedics,
                Pediatrics, Private Ward, Semi-Private Ward

        Important rules:
        - is_active = 1 means the bed is active.
        - bed availability questions should normally filter is_active = 1.
        - Use case-insensitive comparisons for text values when appropriate.
        """,
        "staff_roster": ["staff", "staffing", "nurse", "nurses", "short-staffed", "workload", "headcount", "shift"],
        "departments": ["department", "capacity", "target occupancy"],
        "ipd_admissions": ["admission", "admitted", "discharge", "patient in", "inpatient", "transfer"],
        "supplies": ["supply", "supplies", "stock", "inventory", "shortage", "reorder"],
        "daily_collections": ["collection", "collections", "cash", "upi", "card", "bank transfer", "revenue"],
    }
    selected = []
    for table, words in keyword_map.items():
        if any(w in q for w in words):
            selected.append(table)
    if not selected:
        # Keep enough schema context for common cross-table questions.
        selected = ["beds", "staff_roster", "departments", "ipd_admissions"]
    return "\n".join(TABLES[t] for t in selected)

def safe_sql(sql: str) -> bool:
    cleaned = sql.strip().strip("`").strip()
    if not re.match(r"(?is)^select\b|^with\b", cleaned):
        return False
    banned = r"\b(insert|update|delete|drop|alter|create|replace|attach|detach|pragma|vacuum)\b"
    return re.search(banned, cleaned, flags=re.I) is None

def call_llm(prompt: str) -> str:
    if not GEMINI_API_KEY or genai is None:
        raise RuntimeError("GEMINI_API_KEY is not configured.")
    client = genai.Client(api_key=GEMINI_API_KEY)
    response = client.models.generate_content(
        model=MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(
            temperature=0.1,
            response_mime_type="application/json",
        ),
    )
    return response.text

def generate_sql(question: str, schema: str) -> dict[str, Any]:
    prompt = f"""
You are the SQL planner for a hospital analytics assistant.

Your job is to convert the user's question into ONE correct, read-only SQLite SQL query.

IMPORTANT RULES:

1. Use ONLY the tables and columns present in the supplied schema.
2. Never invent a table, column, metric, or value.
3. SQLite syntax only.
4. Only generate SELECT or WITH queries.
5. Never generate INSERT, UPDATE, DELETE, DROP, ALTER, CREATE, PRAGMA, ATTACH,
   DETACH, VACUUM, or any other write/admin operation.
6. If the requested information cannot be answered from the supplied schema,
   set answerable=false.
7. Use the exact database values when filtering categorical columns.
8. The demonstration database uses these bed status values:
   - Available
   - Occupied
   - Reserved
   - Dirty
9. Do NOT automatically convert database values to lowercase.
10. When comparing text values such as status or ward, prefer case-insensitive
    comparisons using LOWER() when appropriate. For example:

    LOWER(status) = LOWER('Available')

    instead of:

    status = 'available'

11. For bed questions, remember that the relevant table is `beds`.
12. `beds.is_active` is an INTEGER and active records have is_active = 1.
13. For counting records, use COUNT(*).
14. For percentages or ratios, avoid division by zero.
15. For questions asking "how are beds doing", provide a useful breakdown by
    ward/status rather than refusing the question.
16. For occupancy questions, use the `beds` and `ipd_admissions` tables when
    the supplied schema supports the relationship through `beds.id =
    ipd_admissions.bed_id`.
17. Do not answer from your own knowledge. The final answer will be generated
    only from the SQL results.

Question:
{question}

Relevant schema:
{schema}

Return ONLY valid JSON in exactly this structure:

{{
  "answerable": true,
  "sql": "SELECT ...",
  "reason": "short explanation"
}}

If the question cannot be answered from the schema, return:

{{
  "answerable": false,
  "sql": "",
  "reason": "The requested information is not available in the supplied schema."
}}
"""
    
    raw = call_llm(prompt)
    data = json.loads(raw)
    if not data.get("answerable"):
        return {"answerable": False, "sql": "", "reason": data.get("reason", "The schema does not contain this information.")}
    sql = str(data.get("sql", "")).strip()
    if not safe_sql(sql):
        raise ValueError("The generated SQL was not a safe read-only query.")
    return {"answerable": True, "sql": sql, "reason": data.get("reason", "")}

def summarize(question: str, sql: str, rows: list[dict[str, Any]]) -> str:
    prompt = f"""
You are a hospital operations assistant. Answer the user's question ONLY from the SQL result below.
Do not invent facts. If the result is empty, say that no matching records were found.
Be concise and useful. Mention important numbers and breakdowns when present.

Question: {question}
SQL:
{sql}
Retrieved rows:
{json.dumps(rows, default=str)}

Return plain text only.
"""
    return call_llm(prompt)

@app.get("/")
def index():
    return FileResponse(BASE_DIR / "static" / "index.html")

@app.get("/api/health")
def health():
    return {"ok": True, "database": DB_PATH.exists(), "model": MODEL}

@app.post("/api/ask")
def ask(body: Question):
    question = body.question.strip()
    if not question:
        raise HTTPException(400, "Question is required.")

    # Fast honest refusal for a known schema gap.
    if any(term in question.lower() for term in UNSUPPORTED_HINTS):
        return {
            "answer": "I don't have access to that metric in the available hospital schema. I won't invent an answer.",
            "sql": None,
            "rows": [],
            "reasoning": "The supplied schema contains operational tables, but no patient-satisfaction/survey rating table or column.",
            "retrieved_schema": [],
        }

    schema = retrieve_schema(question)
    try:
        plan = generate_sql(question, schema)
    except Exception as exc:
        raise HTTPException(500, f"LLM planning failed: {exc}")

    if not plan["answerable"]:
        return {
            "answer": "I can't answer that from the available database schema.",
            "sql": None,
            "rows": [],
            "reasoning": plan["reason"],
            "retrieved_schema": schema,
        }

    conn = get_conn()
    try:
        cur = conn.execute(plan["sql"])
        rows = [dict(r) for r in cur.fetchmany(100)]
    except Exception as exc:
        raise HTTPException(400, f"Generated SQL could not be executed: {exc}")
    finally:
        conn.close()

    try:
        answer = summarize(question, plan["sql"], rows)
    except Exception:
        # Still return grounded data if the second LLM call is unavailable.
        answer = f"The query returned {len(rows)} row(s). See the retrieved rows below."
    return {
        "answer": answer,
        "sql": plan["sql"],
        "rows": rows,
        "reasoning": "Schema retrieval → read-only SQL generation → SQLite execution → answer grounded in retrieved rows.",
        "retrieved_schema": schema,
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app:app", host="127.0.0.1", port=8001, reload=True)
