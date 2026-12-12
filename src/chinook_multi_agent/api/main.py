"""FastAPI server exposing the Chinook Multi-Agent LangGraph workflow."""

from __future__ import annotations

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from chinook_multi_agent.agents import get_agent_service
from chinook_multi_agent.api.schemas import (
    ApprovalRequest,
    ChatRequest,
    ChatResponse,
    SchemaResponse,
)
from chinook_multi_agent.config import PROJECT_ROOT, get_settings
from chinook_multi_agent.db import get_schema, list_tables
from chinook_multi_agent.scripts.run_benchmark import main

app = FastAPI(
    title="Chinook Multi-Agent API",
    version="0.1.0",
    description="LangGraph multi-agent SQL & Docs assistant over the Chinook SQLite database.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health_check() -> dict[str, object]:
    """Verify API health and whether Chinook.db is present."""
    settings = get_settings()
    db_path = settings.resolved_db_path
    return {
        "status": "ok",
        "llm_provider": settings.llm_provider,
        "db_exists": db_path.exists(),
        "db_path": str(db_path),
        "row_approval_threshold": settings.row_approval_threshold,
        "max_sql_retries": settings.max_sql_retries,
    }


@app.get("/api/schema", response_model=SchemaResponse)
def fetch_schema() -> SchemaResponse:
    """Return Chinook table names and DDL schema."""
    settings = get_settings()
    db_path = settings.resolved_db_path
    try:
        tables = list_tables(db_path)
        ddl = get_schema(db_path, tables)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return SchemaResponse(db_path=str(db_path), tables=tables, schema_ddl=ddl)


@app.post("/api/chat", response_model=ChatResponse)
def chat(request: ChatRequest) -> ChatResponse:
    """Submit a question to the multi-agent supervisor graph."""
    service = get_agent_service()
    try:
        result = service.ask(
            question=request.question,
            thread_id=request.thread_id,
            provider=request.provider,
        )
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Agent execution failed: {exc}") from exc
    return ChatResponse(**result)


@app.post("/api/approve", response_model=ChatResponse)
def approve(request: ApprovalRequest) -> ChatResponse:
    """Resume an interrupted >1,000-row query after human approval or rejection."""
    service = get_agent_service()
    try:
        result = service.resume_approval(
            thread_id=request.thread_id,
            approved=request.approved,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Approval resume failed: {exc}") from exc
    return ChatResponse(**result)


@app.get("/api/benchmark/results")
def read_benchmark_results() -> dict[str, str]:
    """Return the contents of TEST_RESULTS.md if available."""
    results_path = PROJECT_ROOT / "TEST_RESULTS.md"
    if not results_path.exists():
        return {"content": "TEST_RESULTS.md not found yet. Run `uv run python scripts/run_benchmark.py`."}
    return {"content": results_path.read_text(encoding="utf-8")}

@app.post("/api/run_benchmark_test")
def run_benchmark():
    """Runing the test cases of benchmark"""
    results_path = PROJECT_ROOT / "TEST_RESULTS.md"
    main()

    return {"content": results_path.read_text(encoding="utf-8")}

