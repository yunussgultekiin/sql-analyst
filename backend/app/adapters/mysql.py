from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from socket import gaierror
from typing import Any
import pymysql
from pymysql.connections import Connection
from pymysql.cursors import Cursor, DictCursor, SSCursor
from ..catalog.schemas import Catalog
from ..settings import settings
from .catalog_builder import Row, build_catalog
from .protocol import (
    ConnectionTarget,
    ErrorCode,
    QueryResult,
    ResultColumn,
    TargetDatabaseError,
    TargetTimeoutError,
    error_code_for,
    login_error_code
)

MILLISECONDS_PER_SECOND = 1000
CHARSET = "utf8mb4"
TIMEOUT_STATEMENTS = {"mysql": "SET SESSION max_execution_time = %s", "mariadb": "SET SESSION max_statement_time = %s"}
TIMEOUT_UNITS_PER_SECOND = {"mysql": MILLISECONDS_PER_SECOND, "mariadb": 1}
TIMEOUT_ERROR_NUMBERS = frozenset({3024, 1969})
LOGIN_ERROR_NUMBER = 1045
ERROR_NUMBERS_BY_CODE: dict[ErrorCode, tuple[int, ...]] = {
    "database_not_found": (1049,),
    "permission_denied": (1044, 1142, 1143, 1370),
    "unknown_object": (1054, 1146, 1305),
    "syntax_error": (1064,),
    "connection_failed": (2003, 2006, 2013)
}
PLAN_FIELD = "{name}: {value}"
PLAN_FIELD_SEPARATOR = "; "
PLAN_LINE_SEPARATOR = "\n"

START_READ_ONLY = "START TRANSACTION READ ONLY"
ROLLBACK = "ROLLBACK"
SELECT_VERSION = "SELECT VERSION()"
SELECT_DATABASE = "SELECT DATABASE() AS database_name"
EXPLAIN_TEMPLATE = "EXPLAIN {statement}"

SELECT_TABLES = """
    SELECT TABLE_NAME AS table_key, TABLE_SCHEMA AS schema_name, TABLE_NAME AS table_name, TABLE_ROWS AS estimated_row_count
    FROM information_schema.TABLES
    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_TYPE = 'BASE TABLE'
    ORDER BY TABLE_NAME
"""

SELECT_COLUMNS = """
    SELECT TABLE_NAME AS table_key, COLUMN_NAME AS name, COLUMN_TYPE AS data_type, IS_NULLABLE = 'YES' AS is_nullable,
           ORDINAL_POSITION AS ordinal
    FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE()
    ORDER BY TABLE_NAME, ORDINAL_POSITION
"""

SELECT_KEY_COLUMNS = """
    SELECT s.TABLE_NAME AS table_key, s.INDEX_NAME AS constraint_name,
           CASE WHEN s.INDEX_NAME = 'PRIMARY' THEN 'PRIMARY KEY' ELSE 'UNIQUE' END AS constraint_type, s.COLUMN_NAME AS column_name
    FROM information_schema.STATISTICS AS s
    WHERE s.TABLE_SCHEMA = DATABASE() AND s.NON_UNIQUE = 0
      AND NOT EXISTS (
          SELECT 1
          FROM information_schema.STATISTICS AS partial
          WHERE partial.TABLE_SCHEMA = s.TABLE_SCHEMA AND partial.TABLE_NAME = s.TABLE_NAME AND partial.INDEX_NAME = s.INDEX_NAME
            AND (partial.COLUMN_NAME IS NULL OR partial.SUB_PART IS NOT NULL)
      )
    ORDER BY s.TABLE_NAME, s.INDEX_NAME, s.SEQ_IN_INDEX
"""

SELECT_FOREIGN_KEY_COLUMNS = """
    SELECT TABLE_NAME AS table_key, CONSTRAINT_NAME AS constraint_name, COLUMN_NAME AS column_name,
           REFERENCED_TABLE_SCHEMA AS referenced_schema, REFERENCED_TABLE_NAME AS referenced_table,
           REFERENCED_COLUMN_NAME AS referenced_column
    FROM information_schema.KEY_COLUMN_USAGE
    WHERE TABLE_SCHEMA = DATABASE() AND REFERENCED_TABLE_NAME IS NOT NULL
    ORDER BY TABLE_NAME, CONSTRAINT_NAME, ORDINAL_POSITION
"""

def to_target_error(error: pymysql.Error, password: str | None) -> TargetDatabaseError:
    number = error.args[0] if error.args else None
    message = str(error.args[1]) if len(error.args) > 1 else str(error)
    if number in TIMEOUT_ERROR_NUMBERS:
        return TargetTimeoutError(message)
    if number == LOGIN_ERROR_NUMBER:
        return TargetDatabaseError(message, login_error_code(password))
    if isinstance(getattr(error, "original_exception", None), gaierror):
        return TargetDatabaseError(message, "host_not_found")
    return TargetDatabaseError(message, error_code_for(number, ERROR_NUMBERS_BY_CODE))

def fetch_rows(cursor: Cursor, query: str) -> list[Row]:
    cursor.execute(query)
    return list(cursor.fetchall())

def abandon_stream(connection: Connection, cursor: SSCursor) -> None:
    connection.close()
    cursor._result.unbuffered_active = False
    cursor.connection = None

def plan_line(names: list[str], row: tuple[Any, ...]) -> str:
    return PLAN_FIELD_SEPARATOR.join(PLAN_FIELD.format(name=name, value=value) for name, value in zip(names, row) if value is not None)

@dataclass(frozen=True)
class MysqlAdapter:
    target: ConnectionTarget

    @contextmanager
    def connect(self) -> Iterator[Connection]:
        timeout = settings.query_timeout_seconds * TIMEOUT_UNITS_PER_SECOND[self.target.database_type]
        try:
            connection = pymysql.connect(
                host=self.target.host,
                port=self.target.port,
                user=self.target.username,
                password=self.target.password or "",
                database=self.target.database_name,
                charset=CHARSET,
                connect_timeout=settings.target_connect_timeout_seconds
            )
        except pymysql.Error as error:
            raise to_target_error(error, self.target.password) from error
        try:
            with connection.cursor() as cursor:
                cursor.execute(TIMEOUT_STATEMENTS[self.target.database_type], (timeout,))
            yield connection
        except pymysql.Error as error:
            raise to_target_error(error, self.target.password) from error
        finally:
            if connection.open:
                connection.close()

    def test(self) -> str:
        with self.connect() as connection, connection.cursor() as cursor:
            cursor.execute(SELECT_VERSION)
            return cursor.fetchone()[0]

    def read_catalog(self) -> Catalog:
        with self.connect() as connection, connection.cursor(DictCursor) as cursor:
            cursor.execute(SELECT_DATABASE)
            database_name = cursor.fetchone()["database_name"]
            return build_catalog(
                [database_name],
                fetch_rows(cursor, SELECT_TABLES),
                fetch_rows(cursor, SELECT_COLUMNS),
                fetch_rows(cursor, SELECT_KEY_COLUMNS),
                fetch_rows(cursor, SELECT_FOREIGN_KEY_COLUMNS)
            )

    def execute(self, sql: str, max_rows: int) -> QueryResult:
        with self.connect() as connection:
            cursor = connection.cursor(SSCursor)
            cursor.execute(START_READ_ONLY)
            cursor.execute(sql)
            columns = [ResultColumn(name=column[0], data_type=None) for column in cursor.description or []]
            rows = list(cursor.fetchmany(max_rows + 1)) if cursor.description else []
            if len(rows) > max_rows:
                abandon_stream(connection, cursor)
            else:
                cursor.execute(ROLLBACK)
        return QueryResult(columns=columns, rows=rows[:max_rows], truncated=len(rows) > max_rows)

    def explain(self, sql: str) -> str:
        with self.connect() as connection, connection.cursor() as cursor:
            cursor.execute(EXPLAIN_TEMPLATE.format(statement=sql))
            names = [column[0] for column in cursor.description]
            rows = cursor.fetchall()
        return PLAN_LINE_SEPARATOR.join(plan_line(names, row) for row in rows)
