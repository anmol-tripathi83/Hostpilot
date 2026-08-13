# Ask Hospilot — RAG / Schema-Grounded Text-to-SQL

## What this implements

A standalone local RAG service for the Hospilot assessment. A user asks a plain-English hospital question. The service:

1. Retrieves only the relevant database schema context using lightweight keyword/table routing.
2. Sends that schema + question to Gemini to generate a **read-only SQLite SQL query**.
3. Validates the query so it cannot modify the database.
4. Executes the SQL against the local hospital dataset.
5. Shows the generated SQL and retrieved rows in the UI.
6. Generates the final answer from those retrieved rows, so the answer is grounded in database results.
7. Refuses known unsupported metrics instead of inventing values.

## Important data note

The supplied `schema.sql` is explicitly structure-only and contains no rows. Therefore this submission includes a small **local demonstration seed dataset** based only on the operational patterns and example outputs supplied with the assessment. It is not presented as real hospital data. The production schema can be swapped in later without changing the retrieval → SQL → execution → answer architecture.

## Run locally

### 1. Create environment

```bash
cd rag/Anmol
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. Configure Gemini

Copy `.env.example` to `.env` and set:

```text
GEMINI_API_KEY=...
GEMINI_MODEL=gemini-3.1-flash-lite
```

Google AI Studio currently lists Gemini 3.1 Flash-Lite as a stable model suitable for fast, cost-sensitive workloads.

### 3. Create the local database

```bash
python seed.py
```

### 4. Start

```bash
uvicorn app:app --reload --port 8001
```

Open:

`http://127.0.0.1:8001`

## Architecture

```text
Question
   |
   v
Schema retrieval
   |
   v
Relevant table/column context
   |
   v
Gemini Text-to-SQL
   |
   v
Read-only SQL validation
   |
   v
SQLite execution
   |
   +----> generated SQL
   |
   +----> retrieved rows
   |
   v
Gemini grounded summarization
   |
   v
Final answer
```

This is deliberately simpler than a vector database because the source is structured relational data. The important retrieval unit is the relevant **schema**, followed by deterministic retrieval from SQL. This avoids pretending that semantic document embeddings are the right tool for counting beds or aggregating admissions.

## Example questions

- How many ICU beds are available right now?
- Which wards have the highest bed occupancy?
- How are beds doing?
- Which areas are short-staffed tonight?
- What supplies are below their minimum stock?
- What is our average patient satisfaction rating this month? → should refuse because that metric is absent from the schema.

## Safety / correctness

Only SELECT/CTE queries are accepted. INSERT/UPDATE/DELETE/DROP/ALTER and other write operations are rejected. The answer is generated only after SQL execution and is given the retrieved rows as its source.

## What I would improve with more time

- Replace keyword table routing with embedding-based schema retrieval for larger schemas.
- Add SQL AST validation and a database read-only user.
- Use a real Postgres instance and the complete production dataset.
- Add query-result caching and tracing.
- Add more test cases for paraphrases, joins, dates and ambiguous questions.
- Add a small evaluation suite measuring SQL execution correctness rather than only text similarity.
