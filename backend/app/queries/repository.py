from dataclasses import dataclass
from psycopg import Connection
from psycopg.rows import class_row
from ..agent.schemas import AgentUsage
from ..catalog.schemas import ColumnReference
from .schemas import HistoryItem, ValidationResponse
from .validator import RuleResult

HISTORY_COLUMNS = """
    query_history_id, connection_profile_id AS connection_id, source, question, sql_text, status, row_count, duration_ms, error_message,
    executed_at
"""

INSERT_HISTORY = """
    INSERT INTO app.query_history (connection_profile_id, source, question, sql_text, status, row_count, duration_ms, error_message)
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
    RETURNING query_history_id
"""

INSERT_VALIDATION = "INSERT INTO app.validation_result (query_history_id, rule_code, passed, message) VALUES (%s, %s, %s, %s)"

SELECT_HISTORY_PAGE = f"""
    SELECT {HISTORY_COLUMNS}
    FROM app.query_history
    WHERE %s::integer IS NULL OR connection_profile_id = %s
    ORDER BY executed_at DESC, query_history_id DESC
    LIMIT %s OFFSET %s
"""

COUNT_HISTORY = """
    SELECT count(*)
    FROM app.query_history
    WHERE %s::integer IS NULL OR connection_profile_id = %s
"""

SELECT_HISTORY_ITEM = f"SELECT {HISTORY_COLUMNS} FROM app.query_history WHERE query_history_id = %s"

SELECT_VALIDATIONS = """
    SELECT rule_code, passed, message
    FROM app.validation_result
    WHERE query_history_id = %s
    ORDER BY validation_result_id
"""

SELECT_SENSITIVE_COLUMNS = """
    SELECT tc.schema_name, tc.table_name, sc.column_name
    FROM app.sensitive_column AS sc
    JOIN app.table_card AS tc USING (table_card_id)
    WHERE tc.connection_profile_id = %s
"""

SELECT_AGENT_RUN_LINK = "SELECT connection_profile_id AS connection_id, query_history_id FROM app.agent_run WHERE agent_run_id = %s"

LINK_AGENT_RUN = """
    UPDATE app.agent_run
    SET query_history_id = %s
    WHERE agent_run_id = %s AND connection_profile_id = %s AND query_history_id IS NULL
"""

SELECT_AGENT_RUN_USAGE = """
    SELECT provider, model, prompt_tokens, completion_tokens, attempts, latency_ms
    FROM app.agent_run
    WHERE query_history_id = %s
"""

INSERT_AGENT_RUN = """
    INSERT INTO app.agent_run (
        connection_profile_id, question, outcome, provider, model, prompt_tokens, completion_tokens, latency_ms, attempts
    )
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
    RETURNING agent_run_id
"""

HISTORY_NOT_FOUND = "Query history entry not found"

class AgentRunUnavailableError(Exception):
    pass

class HistoryNotFoundError(Exception):
    def __init__(self) -> None:
        super().__init__(HISTORY_NOT_FOUND)

@dataclass(frozen=True)
class AgentRunLink:
    connection_id: int
    query_history_id: int | None

@dataclass(frozen=True)
class HistoryEntry:
    connection_id: int
    source: str
    question: str | None
    sql_text: str
    status: str
    row_count: int | None
    duration_ms: int | None
    error_message: str | None

@dataclass(frozen=True)
class QueryHistoryRepository:
    connection: Connection

    def insert(self, entry: HistoryEntry, validations: list[RuleResult], agent_run_id: int | None) -> int:
        with self.connection.transaction(), self.connection.cursor() as cursor:
            parameters = (
                entry.connection_id,
                entry.source,
                entry.question,
                entry.sql_text,
                entry.status,
                entry.row_count,
                entry.duration_ms,
                entry.error_message
            )
            query_history_id = cursor.execute(INSERT_HISTORY, parameters).fetchone()[0]
            cursor.executemany(INSERT_VALIDATION, [(query_history_id, result.rule_code, result.passed, result.message) for result in validations])
            if agent_run_id is None:
                return query_history_id
            if cursor.execute(LINK_AGENT_RUN, (query_history_id, agent_run_id, entry.connection_id)).rowcount == 0:
                raise AgentRunUnavailableError
        return query_history_id

    def get_agent_run_link(self, agent_run_id: int) -> AgentRunLink | None:
        with self.connection.cursor(row_factory=class_row(AgentRunLink)) as cursor:
            return cursor.execute(SELECT_AGENT_RUN_LINK, (agent_run_id,)).fetchone()

    def get_agent_run_usage(self, query_history_id: int) -> AgentUsage | None:
        with self.connection.cursor(row_factory=class_row(AgentUsage)) as cursor:
            return cursor.execute(SELECT_AGENT_RUN_USAGE, (query_history_id,)).fetchone()

    def list_page(self, connection_id: int | None, limit: int, offset: int) -> list[HistoryItem]:
        parameters = (connection_id, connection_id, limit, offset)
        with self.connection.cursor(row_factory=class_row(HistoryItem)) as cursor:
            return cursor.execute(SELECT_HISTORY_PAGE, parameters).fetchall()

    def count(self, connection_id: int | None) -> int:
        return self.connection.execute(COUNT_HISTORY, (connection_id, connection_id)).fetchone()[0]

    def find(self, query_history_id: int) -> HistoryItem:
        with self.connection.cursor(row_factory=class_row(HistoryItem)) as cursor:
            item = cursor.execute(SELECT_HISTORY_ITEM, (query_history_id,)).fetchone()
        if item is None:
            raise HistoryNotFoundError
        return item

    def list_validations(self, query_history_id: int) -> list[ValidationResponse]:
        with self.connection.cursor(row_factory=class_row(ValidationResponse)) as cursor:
            return cursor.execute(SELECT_VALIDATIONS, (query_history_id,)).fetchall()

    def list_sensitive_columns(self, connection_id: int) -> set[ColumnReference]:
        return set(self.connection.execute(SELECT_SENSITIVE_COLUMNS, (connection_id,)).fetchall())

@dataclass(frozen=True)
class AgentRunRepository:
    connection: Connection

    def insert(self, connection_id: int, question: str, outcome: str, usage: AgentUsage) -> int:
        parameters = (
            connection_id,
            question,
            outcome,
            usage.provider,
            usage.model,
            usage.prompt_tokens,
            usage.completion_tokens,
            usage.latency_ms,
            usage.attempts
        )
        return self.connection.execute(INSERT_AGENT_RUN, parameters).fetchone()[0]
