from typing import Annotated
from fastapi import APIRouter, HTTPException, Query, status
from ..adapters.registry import open_adapter
from ..dependencies import Cipher, DatabaseConnection
from ..settings import settings
from .repository import AgentRunUnavailableError, HistoryEntry, QueryHistoryRepository
from .runner import history_error_code, run_query, to_json_rows, to_validation_responses
from .schemas import HistoryDetail, HistoryPage, QueryRequest, QueryRunResponse, ResultColumnResponse

DEFAULT_HISTORY_LIMIT = 20
MAX_HISTORY_LIMIT = 100
AGENT_RUN_NOT_FOUND = "Agent run not found"
AGENT_RUN_OTHER_CONNECTION = "Agent run belongs to another connection"
AGENT_RUN_ALREADY_LINKED = "Agent run is already linked to a query"

router = APIRouter()

def check_agent_run(history: QueryHistoryRepository, agent_run_id: int | None, connection_id: int) -> None:
    if agent_run_id is None:
        return
    link = history.get_agent_run_link(agent_run_id)
    if link is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, AGENT_RUN_NOT_FOUND)
    if link.connection_id != connection_id:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, AGENT_RUN_OTHER_CONNECTION)
    if link.query_history_id is not None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, AGENT_RUN_ALREADY_LINKED)

@router.post("/queries/run", response_model=QueryRunResponse)
def run(request: QueryRequest, connection: DatabaseConnection, cipher: Cipher) -> QueryRunResponse:
    target = open_adapter(connection, cipher, request.connection_id)
    history = QueryHistoryRepository(connection)
    check_agent_run(history, request.agent_run_id, request.connection_id)
    sensitive_columns = history.list_sensitive_columns(request.connection_id)
    outcome = run_query(target.adapter, request.sql, target.dialect, sensitive_columns, request.source, settings.max_rows, request.language)
    rows = [] if outcome.result is None else outcome.result.rows
    columns = [] if outcome.result is None else outcome.result.columns
    entry = HistoryEntry(
        connection_id=request.connection_id,
        source=request.source,
        question=request.question,
        sql_text=request.sql,
        status=outcome.status,
        row_count=None if outcome.result is None else len(rows),
        duration_ms=outcome.duration_ms,
        error_message=outcome.error_message
    )
    try:
        query_history_id = history.insert(entry, outcome.validations, request.agent_run_id)
    except AgentRunUnavailableError as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, AGENT_RUN_ALREADY_LINKED) from error
    return QueryRunResponse(
        query_history_id=query_history_id,
        status=outcome.status,
        columns=[ResultColumnResponse(name=column.name, data_type=column.data_type) for column in columns],
        rows=to_json_rows(rows),
        row_count=entry.row_count,
        truncated=outcome.result is not None and outcome.result.truncated,
        duration_ms=outcome.duration_ms,
        validations=to_validation_responses(outcome.validations),
        plan=outcome.plan,
        error_message=outcome.error_message,
        error_code=outcome.error_code,
        analysis=outcome.analysis
    )

@router.get("/history", response_model=HistoryPage)
def list_history(
    connection: DatabaseConnection,
    connection_id: int | None = None,
    limit: Annotated[int, Query(ge=1, le=MAX_HISTORY_LIMIT)] = DEFAULT_HISTORY_LIMIT,
    offset: Annotated[int, Query(ge=0)] = 0
) -> HistoryPage:
    history = QueryHistoryRepository(connection)
    return HistoryPage(items=history.list_page(connection_id, limit, offset), total=history.count(connection_id))

@router.get("/history/{query_history_id}", response_model=HistoryDetail)
def get_history(query_history_id: int, connection: DatabaseConnection) -> HistoryDetail:
    history = QueryHistoryRepository(connection)
    item = history.find(query_history_id)
    validations = history.list_validations(query_history_id)
    return HistoryDetail(
        **item.model_dump(),
        validations=validations,
        error_code=history_error_code(item.status, validations),
        agent_run=history.get_agent_run_usage(query_history_id)
    )
