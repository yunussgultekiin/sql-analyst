import json
import logging
from collections.abc import Callable, Iterator
from functools import partial
from typing import Any
from fastapi import APIRouter, status
from fastapi.responses import StreamingResponse
from psycopg_pool import ConnectionPool
from ..adapters.protocol import TargetDatabaseError
from ..connections.repository import ConnectionNotFoundError
from ..dependencies import Cipher, DatabasePool
from ..queries.repository import AgentRunRepository
from ..semantic.repository import SemanticRepository
from ..semantic.sync import sync_connection
from .flow import AgentEvent, not_configured_events, request_language, stream_nl2sql
from .schemas import AgentStatusResponse, AgentUsage, Nl2SqlRequest
from .service import Agent, AgentService

EVENT_STREAM = "text/event-stream"
STREAM_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
EVENT_TEMPLATE = "event: {name}\ndata: {data}\n\n"
ERROR_EVENT = "error"
AGENT_RUN_ID_KEY = "agent_run_id"
AGENT_FAILED = "The agent stopped unexpectedly."
logger = logging.getLogger(__name__)

RecordAgentRun = Callable[[str, AgentUsage], int]

router = APIRouter()

def format_event(name: str, data: dict[str, Any]) -> str:
    return EVENT_TEMPLATE.format(name=name, data=json.dumps(data, ensure_ascii=False))

def event_stream(events: Iterator[str]) -> StreamingResponse:
    return StreamingResponse(events, media_type=EVENT_STREAM, headers=STREAM_HEADERS)

def record_agent_run(pool: ConnectionPool, connection_id: int, question: str, outcome: str, usage: AgentUsage) -> int:
    with pool.connection() as connection:
        return AgentRunRepository(connection).insert(connection_id, question, outcome, usage)

def agent_events(agent: AgentService, request: Nl2SqlRequest) -> Iterator[AgentEvent]:
    if agent.llm is None or agent.graph is None:
        return not_configured_events(request)
    return stream_nl2sql(agent.graph, agent.llm, request, agent.timeout_seconds)

def nl2sql_events(agent: AgentService, request: Nl2SqlRequest, record: RecordAgentRun) -> Iterator[str]:
    try:
        for event in agent_events(agent, request):
            if event.outcome is None:
                yield format_event(event.name, event.data)
                continue
            agent_run_id = record(event.outcome, AgentUsage.model_validate(event.data["usage"]))
            yield format_event(event.name, event.data | {AGENT_RUN_ID_KEY: agent_run_id})
            return
    except Exception:
        logger.exception("nl2sql failed for connection %s", request.connection_id)
        yield format_event(ERROR_EVENT, {"message": AGENT_FAILED, "language": request_language(request)})

@router.get("/agent/status", response_model=AgentStatusResponse)
def agent_status(agent: Agent) -> AgentStatusResponse:
    if agent.llm is None:
        return AgentStatusResponse(available=False, model=agent.configured_model)
    return AgentStatusResponse(available=agent.llm.is_available(), model=agent.llm.model)

@router.post("/nl2sql", response_class=StreamingResponse, responses={status.HTTP_200_OK: {"content": {EVENT_STREAM: {}}}})
def nl2sql(request: Nl2SqlRequest, pool: DatabasePool, cipher: Cipher, agent: Agent) -> StreamingResponse:
    with pool.connection() as connection:
        state = SemanticRepository(connection).get_sync_state(request.connection_id)
        if state is None:
            raise ConnectionNotFoundError
        if state.semantic_synced_at is None:
            try:
                sync_connection(connection, cipher, request.connection_id)
            except TargetDatabaseError as error:
                return event_stream(iter([format_event(ERROR_EVENT, {"message": error.message, "language": request_language(request)})]))
    record = partial(record_agent_run, pool, request.connection_id, request.question)
    return event_stream(nl2sql_events(agent, request, record))
