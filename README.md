# Chinook Multi-Agent Assistant (`uv` + LangGraph + FastAPI + Streamlit)

A modular multi-agent system built over the **Chinook SQLite music store database**, extending the P11 Guarded SQL Agent into a Supervisor + Specialist architecture with a FastAPI backend, Streamlit UI, and `uv` dependency management.

## Architecture

```mermaid
flowchart TD
    UI["Streamlit UI (frontend/app.py)"] <--> API["FastAPI Server (/api/chat, /api/approve, /api/schema)"]
    API <--> SUP["Supervisor Agent (Router)"]
    SUP -->|schema| SCH["Schema Explorer Agent (list_tables, get_schema)"]
    SUP -->|docs| DOC["Docs Search Agent (docs/*.md)"]
    SUP -->|sql| WSQL["Guarded SQL Agent: write_sql"]
    SUP -->|general| ANA["Analyst Agent (Synthesizer)"]
    WSQL --> CHK["check_query (blocks INSERT/UPDATE/DELETE/DROP)"]
    CHK -->|error & attempts < 3| WSQL
    CHK -->|valid| RUN["run_query (SQLite ?mode=ro + HITL >1,000 rows)"]
    RUN -->|error & attempts < 3| WSQL
    RUN -->|ok / approved / rejected| ANA
    SCH --> ANA
    DOC --> ANA
```

### P11 Requirements Covered
- **Day 6:** `list_tables` and `get_schema` tools + 3-document search tool (`docs/*.md`).
- **Day 7:** `write_sql` $\rightarrow$ `check_query` $\rightarrow$ `run_query` self-correction retry loop (max 3 attempts).
- **Day 8:** Blocks `INSERT` / `UPDATE` / `DELETE` / `DROP` (and other mutating/DDL statements), opens SQLite in read-only URI mode (`?mode=ro`), and pauses via LangGraph `interrupt()` for human approval whenever a query returns `> 1,000` rows.
- **Day 9:** 10-case benchmark runner (`scripts/run_benchmark.py`) that records pass/fail and retry counts into `TEST_RESULTS.md`.
- **Day 10:** Production-ready repo, `README.md`, and interactive Streamlit UI for live audience Q&A.

## Quickstart with `uv`

1. **Install dependencies:**
   ```bash
   uv sync --extra dev
   ```

2. **Configure environment variables:**
   ```bash
   cp .env.example .env
   # Set GROQ_API_KEY (or GOOGLE_API_KEY + LLM_PROVIDER=google)
   ```

3. **Download the Chinook SQLite database** (or copy your existing `database/Chinook.db`):
   ```bash
   uv run python scripts/download_chinook.py
   ```

4. **Start the FastAPI backend** (Terminal 1):
   ```bash
   uv run uvicorn chinook_multi_agent.api.main:app --reload --port 8000
   ```

5. **Start the Streamlit UI** (Terminal 2):
   ```bash
   uv run streamlit run frontend/app.py
   ```

## Running Tests & Benchmark

- **Unit tests (SQL guardrails & read-only SQLite tools):**
  ```bash
  uv run pytest
  ```
- **10-question benchmark (updates `TEST_RESULTS.md`):**
  ```bash
  uv run python scripts/run_benchmark.py
  ```

## API Endpoints

| Method | Endpoint | Purpose |
| :--- | :--- | :--- |
| `GET` | `/health` | Health check, active provider, DB presence, and guardrail thresholds |
| `GET` | `/api/schema` | Returns Chinook table list and DDL schema |
| `POST` | `/api/chat` | Runs the multi-agent graph; returns `status: "completed"` or `"approval_required"` |
| `POST` | `/api/approve` | Resumes an interrupted `thread_id` with `{"approved": true \| false}` |
| `POST` | `/api/run_benchmark_test` | Store results `TEST_RESULTS.md` for the Streamlit Run Benchmark tab |
| `GET` | `/api/benchmark/results` | Serves `TEST_RESULTS.md` for the Streamlit Benchmark tab |
