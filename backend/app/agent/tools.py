from dataclasses import dataclass
from psycopg import Connection
from pydantic import BaseModel
from sqlglot import exp
from ..adapters.protocol import DatabaseAdapter, TargetDatabaseError
from ..adapters.registry import open_adapter
from ..catalog.schemas import Catalog, CatalogColumn, CatalogForeignKey, CatalogTable, ColumnReference
from ..dependencies import PasswordCipher
from ..queries.repository import QueryHistoryRepository
from ..queries.runner import PlanOutcome, plan_query
from .errors import AgentError

TEXT_TYPE_MARKERS = ("char", "text", "clob", "string", "enum")
MAX_COLUMN_VALUES = 20
TABLE_NAME = "{schema}.{table}"
UNKNOWN_TABLES = "Unknown tables: {names}"
NAME_SEPARATOR = ", "
AGENT_SOURCE = "agent"

class ContextColumn(BaseModel):
    name: str
    data_type: str
    nullable: bool
    is_primary_key: bool
    is_sensitive: bool
    values: list[str] | None

class ContextTable(BaseModel):
    schema_name: str
    table_name: str
    columns: list[ContextColumn]
    foreign_keys: list[CatalogForeignKey]

@dataclass(frozen=True)
class AgentTarget:
    adapter: DatabaseAdapter
    dialect: str
    sensitive_columns: set[ColumnReference]
    catalog: Catalog

def is_text_type(data_type: str) -> bool:
    lowered = data_type.lower()
    return any(marker in lowered for marker in TEXT_TYPE_MARKERS)

def quoted_column(name: str) -> exp.Column:
    return exp.column(name, quoted=True)

def distinct_values_sql(table: CatalogTable, column: CatalogColumn, dialect: str) -> str:
    return (
        exp.select(quoted_column(column.name))
        .distinct()
        .from_(exp.table_(table.table_name, db=table.schema_name, quoted=True))
        .where(exp.not_(quoted_column(column.name).is_(exp.null())))
        .order_by(quoted_column(column.name))
        .sql(dialect=dialect)
    )

def sample_values(adapter: DatabaseAdapter, table: CatalogTable, column: CatalogColumn, dialect: str) -> list[str] | None:
    try:
        result = adapter.execute(distinct_values_sql(table, column, dialect), MAX_COLUMN_VALUES)
    except TargetDatabaseError:
        return None
    if result.truncated:
        return None
    return [str(value) for (value,) in result.rows]

def table_name(table: CatalogTable) -> str:
    return TABLE_NAME.format(schema=table.schema_name, table=table.table_name)

def open_agent_target(connection: Connection, cipher: PasswordCipher, connection_id: int) -> AgentTarget:
    opened = open_adapter(connection, cipher, connection_id)
    sensitive_columns = QueryHistoryRepository(connection).list_sensitive_columns(connection_id)
    return AgentTarget(adapter=opened.adapter, dialect=opened.dialect, sensitive_columns=sensitive_columns, catalog=opened.adapter.read_catalog())

def context_column(target: AgentTarget, table: CatalogTable, column: CatalogColumn) -> ContextColumn:
    sensitive = (table.schema_name, table.table_name, column.name) in target.sensitive_columns
    sampled = not sensitive and is_text_type(column.data_type)
    return ContextColumn(
        name=column.name,
        data_type=column.data_type,
        nullable=column.is_nullable,
        is_primary_key=column.name in table.primary_key,
        is_sensitive=sensitive,
        values=sample_values(target.adapter, table, column, target.dialect) if sampled else None
    )

def context_table(target: AgentTarget, table: CatalogTable) -> ContextTable:
    columns = [context_column(target, table, column) for column in table.columns]
    return ContextTable(schema_name=table.schema_name, table_name=table.table_name, columns=columns, foreign_keys=table.foreign_keys)

def schema_context(target: AgentTarget, tables: list[str]) -> list[ContextTable]:
    catalog_tables = {table_name(table): table for table in target.catalog.tables}
    requested = list(dict.fromkeys(tables))
    unknown = [name for name in requested if name not in catalog_tables]
    if unknown:
        raise AgentError(UNKNOWN_TABLES.format(names=NAME_SEPARATOR.join(unknown)))
    return [context_table(target, catalog_tables[name]) for name in requested]

def explain(target: AgentTarget, sql: str) -> PlanOutcome:
    return plan_query(target.adapter, sql, target.dialect, target.sensitive_columns, AGENT_SOURCE, target.catalog)
