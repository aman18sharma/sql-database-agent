"""Pydantic request and response models for the FastAPI backend."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1, description="Natural-language user question.")
    thread_id: str | None = Field(default=None, description="Optional session thread ID.")
    provider: Literal["groq", "google"] | None = Field(
        default=None, description="Override LLM provider ('groq' or 'google')."
    )


class ApprovalRequest(BaseModel):
    thread_id: str = Field(..., min_length=1, description="Interrupted session thread ID.")
    approved: bool = Field(..., description="Whether the human approves displaying >1,000 rows.")


class ChatResponse(BaseModel):
    thread_id: str
    status: Literal["completed", "approval_required"]
    route: str | None = None
    route_reason: str | None = None
    sql_query: str | None = None
    columns: list[str] = Field(default_factory=list)
    rows: list[dict[str, Any]] = Field(default_factory=list)
    row_count: int = 0
    approval_status: str | None = None
    attempts: int = 0
    error: str | None = None
    answer: str = ""
    trace: list[str] = Field(default_factory=list)
    interrupt: dict[str, Any] | None = None


class SchemaResponse(BaseModel):
    db_path: str
    tables: list[str]
    schema_ddl: str
