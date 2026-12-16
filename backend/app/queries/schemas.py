from datetime import datetime
from typing import Any, Literal, Self
from pydantic import BaseModel, model_validator
from ..adapters.protocol import ErrorCode
from ..agent.schemas import AgentUsage
from ..analysis.schemas import AnalysisResult
from ..analysis.texts import DEFAULT_LANGUAGE, Language

QueryStatus = Literal["succeeded", "failed", "rejected", "timed_out"]
QuerySource = Literal["manual", "agent"]

class QueryRequest(BaseModel):
    connection_id: int
    sql: str
    source: QuerySource = "manual"
    question: str | None = None
    agent_run_id: int | None = None
    language: Language = DEFAULT_LANGUAGE

    @model_validator(mode="after")
    def require_question_for_agent(self) -> Self:
        if self.source == "agent" and not self.question:
            raise ValueError("question is required when source is agent")
        return self

    @model_validator(mode="after")
    def allow_agent_run_only_for_agent(self) -> Self:
        if self.agent_run_id is not None and self.source != "agent":
            raise ValueError("agent_run_id is only allowed when source is agent")
        return self

class ValidationResponse(BaseModel):
    rule_code: str
    passed: bool
    message: str

class ResultColumnResponse(BaseModel):
    name: str
    data_type: str | None

class QueryRunResponse(BaseModel):
    query_history_id: int
    status: QueryStatus
    columns: list[ResultColumnResponse]
    rows: list[list[Any]]
    row_count: int | None
    truncated: bool
    duration_ms: int | None
    validations: list[ValidationResponse]
    plan: str | None
    error_message: str | None
    error_code: ErrorCode | None
    analysis: AnalysisResult | None

class HistoryItem(BaseModel):
    query_history_id: int
    connection_id: int
    source: QuerySource
    question: str | None
    sql_text: str
    status: QueryStatus
    row_count: int | None
    duration_ms: int | None
    error_message: str | None
    executed_at: datetime

class HistoryPage(BaseModel):
    items: list[HistoryItem]
    total: int

class HistoryDetail(HistoryItem):
    validations: list[ValidationResponse]
    error_code: ErrorCode | None
    agent_run: AgentUsage | None
