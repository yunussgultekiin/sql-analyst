import re
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any
import psycopg
from psycopg import sql as psycopg_sql
from psycopg.errors import QueryCanceled
from psycopg.rows import dict_row
from ..catalog.schemas import Catalog, CatalogColumn, CatalogForeignKey, CatalogTable
from ..settings import settings
from .protocol import ConnectionTarget, ErrorCode, QueryResult, ResultColumn, TargetDatabaseError, TargetTimeoutError, login_error_code

MILLISECONDS_PER_SECOND = 1000
RESULT_CURSOR_NAME = "query_result"
PLAN_LINE_SEPARATOR = "\n"
LOGIN_ERROR_MARKERS = ("no password supplied", "authentication failed")
UNKNOWN_DATABASE_PATTERN = re.compile(r'database ".*" does not exist')
UNKNOWN_HOST_MARKER = "failed to resolve host"
ERROR_CODES_BY_SQLSTATE: dict[str, ErrorCode] = {
    "42P01": "unknown_object",
    "42703": "unknown_object",
    "42883": "unknown_object",
    "42601": "syntax_error",
    "42501": "permission_denied"
}

VISIBLE_TABLES = """
    WITH visible_table AS (
        SELECT c.oid AS table_oid, n.nspname AS schema_name, c.relname AS table_name, c.reltuples
        FROM pg_class AS c
        JOIN pg_namespace AS n ON n.oid = c.relnamespace
        WHERE c.relkind IN ('r', 'p')
          AND n.nspname NOT IN ('pg_catalog', 'information_schema', 'pg_toast')
          AND has_any_column_privilege(c.oid, 'SELECT')
    )
"""

SELECT_SERVER_VERSION = "SHOW server_version"
SELECT_SEARCH_PATH = "SELECT current_schemas(false) AS search_path"
EXPLAIN_TEMPLATE = "EXPLAIN (FORMAT TEXT) {statement}"

SELECT_TABLES = f"""
    {VISIBLE_TABLES}
    SELECT table_oid, schema_name, table_name, CASE WHEN reltuples < 0 THEN NULL ELSE reltuples::bigint END AS estimated_row_count
    FROM visible_table
    ORDER BY schema_name, table_name
"""

SELECT_COLUMNS = f"""
    {VISIBLE_TABLES}
    SELECT a.attrelid AS table_oid, a.attname AS name, format_type(a.atttypid, a.atttypmod) AS data_type,
           NOT a.attnotnull AS is_nullable, a.attnum AS ordinal
    FROM pg_attribute AS a
    JOIN visible_table AS t ON t.table_oid = a.attrelid
    WHERE a.attnum > 0 AND NOT a.attisdropped
    ORDER BY a.attrelid, a.attnum
"""

SELECT_UNIQUE_KEYS = f"""
    {VISIBLE_TABLES}
    SELECT i.indrelid AS table_oid, i.indisprimary AS is_primary, array_agg(a.attname ORDER BY k.position) AS columns
    FROM pg_index AS i
    JOIN visible_table AS t ON t.table_oid = i.indrelid
    JOIN pg_class AS index_class ON index_class.oid = i.indexrelid
    CROSS JOIN LATERAL unnest(i.indkey) WITH ORDINALITY AS k (attnum, position)
    JOIN pg_attribute AS a ON a.attrelid = i.indrelid AND a.attnum = k.attnum
    WHERE i.indisunique AND i.indpred IS NULL AND k.position <= i.indnkeyatts
    GROUP BY i.indexrelid, i.indrelid, i.indisprimary, i.indnkeyatts, index_class.relname
    HAVING count(*) = i.indnkeyatts
    ORDER BY i.indrelid, i.indisprimary DESC, index_class.relname
"""

SELECT_FOREIGN_KEYS = f"""
    {VISIBLE_TABLES}
    SELECT con.conrelid AS table_oid, con.conname AS name, array_agg(child_column.attname ORDER BY k.position) AS columns,
           parent_namespace.nspname AS referenced_schema, parent.relname AS referenced_table,
           array_agg(parent_column.attname ORDER BY k.position) AS referenced_columns
    FROM pg_constraint AS con
    JOIN visible_table AS t ON t.table_oid = con.conrelid
    CROSS JOIN LATERAL unnest(con.conkey, con.confkey) WITH ORDINALITY AS k (child_attnum, parent_attnum, position)
    JOIN pg_attribute AS child_column ON child_column.attrelid = con.conrelid AND child_column.attnum = k.child_attnum
    JOIN pg_class AS parent ON parent.oid = con.confrelid
    JOIN pg_namespace AS parent_namespace ON parent_namespace.oid = parent.relnamespace
    JOIN pg_attribute AS parent_column ON parent_column.attrelid = con.confrelid AND parent_column.attnum = k.parent_attnum
    WHERE con.contype = 'f'
    GROUP BY con.oid, con.conrelid, con.conname, parent_namespace.nspname, parent.relname
    ORDER BY con.conrelid, con.conname
"""

Row = dict[str, Any]

def group_by_table(rows: list[Row]) -> defaultdict[int, list[Row]]:
    grouped: defaultdict[int, list[Row]] = defaultdict(list)
    for row in rows:
        grouped[row["table_oid"]].append(row)
    return grouped

def build_table(table: Row, columns: list[Row], unique_keys: list[Row], foreign_keys: list[Row]) -> CatalogTable:
    primary_key = next((key["columns"] for key in unique_keys if key["is_primary"]), [])
    unique_column_sets = dict.fromkeys(tuple(key["columns"]) for key in unique_keys if not key["is_primary"])
    return CatalogTable(
        schema_name=table["schema_name"],
        table_name=table["table_name"],
        estimated_row_count=table["estimated_row_count"],
        columns=[CatalogColumn.model_validate(column) for column in columns],
        primary_key=primary_key,
        unique_constraints=[list(column_set) for column_set in unique_column_sets],
        foreign_keys=[CatalogForeignKey.model_validate(key) for key in foreign_keys]
    )

def connection_error_code(message: str, password: str | None) -> ErrorCode:
    if any(marker in message for marker in LOGIN_ERROR_MARKERS):
        return login_error_code(password)
    if UNKNOWN_DATABASE_PATTERN.search(message):
        return "database_not_found"
    return "host_not_found" if UNKNOWN_HOST_MARKER in message else "connection_failed"

def to_target_error(error: psycopg.Error, password: str | None) -> TargetDatabaseError:
    message = str(error)
    if isinstance(error, QueryCanceled):
        return TargetTimeoutError(message)
    if error.sqlstate is None:
        return TargetDatabaseError(message, connection_error_code(message, password))
    return TargetDatabaseError(message, ERROR_CODES_BY_SQLSTATE.get(error.sqlstate, "database_error"))

@dataclass(frozen=True)
class PostgresAdapter:
    target: ConnectionTarget

    @contextmanager
    def connect(self) -> Iterator[psycopg.Connection]:
        statement_timeout_ms = settings.query_timeout_seconds * MILLISECONDS_PER_SECOND
        try:
            with psycopg.connect(
                host=self.target.host,
                port=self.target.port,
                dbname=self.target.database_name,
                user=self.target.username,
                password=self.target.password,
                connect_timeout=settings.target_connect_timeout_seconds,
                options=f"-c statement_timeout={statement_timeout_ms}"
            ) as connection:
                connection.read_only = True
                yield connection
        except psycopg.Error as error:
            raise to_target_error(error, self.target.password) from error

    def test(self) -> str:
        with self.connect() as connection:
            return connection.execute(SELECT_SERVER_VERSION).fetchone()[0]

    def read_catalog(self) -> Catalog:
        with self.connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            search_path = cursor.execute(SELECT_SEARCH_PATH).fetchone()["search_path"]
            tables = cursor.execute(SELECT_TABLES).fetchall()
            columns = group_by_table(cursor.execute(SELECT_COLUMNS).fetchall())
            unique_keys = group_by_table(cursor.execute(SELECT_UNIQUE_KEYS).fetchall())
            foreign_keys = group_by_table(cursor.execute(SELECT_FOREIGN_KEYS).fetchall())
        return Catalog(search_path=search_path, tables=[
            build_table(table, columns[table["table_oid"]], unique_keys[table["table_oid"]], foreign_keys[table["table_oid"]])
            for table in tables
        ])

    def execute(self, sql: str, max_rows: int) -> QueryResult:
        with self.connect() as connection, connection.cursor(name=RESULT_CURSOR_NAME) as cursor:
            cursor.execute(psycopg_sql.SQL(sql))
            columns = [ResultColumn(name=column.name, data_type=column.type_display) for column in cursor.description]
            rows = cursor.fetchmany(max_rows + 1)
        return QueryResult(columns=columns, rows=rows[:max_rows], truncated=len(rows) > max_rows)

    def explain(self, sql: str) -> str:
        with self.connect() as connection:
            rows = connection.execute(psycopg_sql.SQL(EXPLAIN_TEMPLATE.format(statement=sql))).fetchall()
        return PLAN_LINE_SEPARATOR.join(line for (line,) in rows)
