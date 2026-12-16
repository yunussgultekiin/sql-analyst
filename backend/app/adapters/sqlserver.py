import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
import pymssql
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

TIMEOUT_MARKER = "DB-Lib error message 20003,"
DB_LIBRARY_HEADER = re.compile(r"DB-Lib error message \d+, severity \d+:")
WHITESPACE = re.compile(r"\s+")
MESSAGE_ENCODING = "utf-8"
UNREACHABLE_MARKER = "DB-Lib error message 20009,"
UNKNOWN_DATABASE_MARKER = "DB-Lib error message 20018, severity 11:"
ERROR_NUMBERS_BY_CODE: dict[ErrorCode, tuple[int, ...]] = {
    "unknown_object": (195, 207, 208, 4121),
    "syntax_error": (102, 156),
    "permission_denied": (229, 230, 262)
}
PLAN_LINE_SEPARATOR = "\n"

SELECT_VERSION = "SELECT @@VERSION"
SELECT_SEARCH_PATH = "SELECT SCHEMA_NAME() AS schema_name"
SHOWPLAN_ON = "SET SHOWPLAN_TEXT ON"
SHOWPLAN_OFF = "SET SHOWPLAN_TEXT OFF"

VISIBLE_TABLES = """
    WITH visible_table AS (
        SELECT t.object_id, s.name AS schema_name, t.name AS table_name
        FROM sys.tables AS t
        JOIN sys.schemas AS s ON s.schema_id = t.schema_id
        WHERE t.is_ms_shipped = 0 AND HAS_PERMS_BY_NAME(QUOTENAME(s.name) + N'.' + QUOTENAME(t.name), N'OBJECT', N'SELECT') = 1
    )
"""

SELECT_TABLES = f"""
    {VISIBLE_TABLES}
    SELECT v.object_id AS table_key, v.schema_name, v.table_name,
           (SELECT SUM(p.rows) FROM sys.partitions AS p WHERE p.object_id = v.object_id AND p.index_id IN (0, 1)) AS estimated_row_count
    FROM visible_table AS v
    ORDER BY v.schema_name, v.table_name
"""

SELECT_COLUMNS = f"""
    {VISIBLE_TABLES}
    SELECT c.object_id AS table_key, c.name,
           CASE
               WHEN ty.name IN (N'varchar', N'char', N'varbinary', N'binary')
                   THEN ty.name + N'(' + CASE WHEN c.max_length = -1 THEN N'max' ELSE CAST(c.max_length AS nvarchar(10)) END + N')'
               WHEN ty.name IN (N'nvarchar', N'nchar')
                   THEN ty.name + N'(' + CASE WHEN c.max_length = -1 THEN N'max' ELSE CAST(c.max_length / 2 AS nvarchar(10)) END + N')'
               WHEN ty.name IN (N'decimal', N'numeric')
                   THEN ty.name + N'(' + CAST(c.precision AS nvarchar(10)) + N',' + CAST(c.scale AS nvarchar(10)) + N')'
               ELSE ty.name
           END AS data_type,
           c.is_nullable, c.column_id AS ordinal
    FROM sys.columns AS c
    JOIN visible_table AS v ON v.object_id = c.object_id
    JOIN sys.types AS ty ON ty.user_type_id = c.user_type_id
    ORDER BY c.object_id, c.column_id
"""

SELECT_KEY_COLUMNS = f"""
    {VISIBLE_TABLES}
    SELECT i.object_id AS table_key, i.name AS constraint_name,
           CASE WHEN i.is_primary_key = 1 THEN N'PRIMARY KEY' ELSE N'UNIQUE' END AS constraint_type, c.name AS column_name
    FROM sys.indexes AS i
    JOIN visible_table AS v ON v.object_id = i.object_id
    JOIN sys.index_columns AS ic ON ic.object_id = i.object_id AND ic.index_id = i.index_id
    JOIN sys.columns AS c ON c.object_id = ic.object_id AND c.column_id = ic.column_id
    WHERE i.is_unique = 1 AND i.has_filter = 0 AND ic.key_ordinal > 0 AND ic.is_included_column = 0
    ORDER BY i.object_id, i.name, ic.key_ordinal
"""

SELECT_FOREIGN_KEY_COLUMNS = f"""
    {VISIBLE_TABLES}
    SELECT fk.parent_object_id AS table_key, fk.name AS constraint_name, pc.name AS column_name,
           OBJECT_SCHEMA_NAME(fk.referenced_object_id) AS referenced_schema, OBJECT_NAME(fk.referenced_object_id) AS referenced_table,
           rc.name AS referenced_column
    FROM sys.foreign_keys AS fk
    JOIN visible_table AS v ON v.object_id = fk.parent_object_id
    JOIN sys.foreign_key_columns AS fkc ON fkc.constraint_object_id = fk.object_id
    JOIN sys.columns AS pc ON pc.object_id = fkc.parent_object_id AND pc.column_id = fkc.parent_column_id
    JOIN sys.columns AS rc ON rc.object_id = fkc.referenced_object_id AND rc.column_id = fkc.referenced_column_id
    ORDER BY fk.parent_object_id, fk.name, fkc.constraint_column_id
"""

def error_details(error: pymssql.Error) -> tuple[int | None, str]:
    details = error.args[0] if error.args and isinstance(error.args[0], tuple) else error.args
    if len(details) < 2:
        return None, str(error)
    number, text = details[:2]
    return number, text.decode(MESSAGE_ENCODING, errors="replace") if isinstance(text, bytes) else str(text)

def clean_message(text: str) -> str:
    return WHITESPACE.sub(" ", DB_LIBRARY_HEADER.sub(" ", text)).strip()

def to_connection_error(error: pymssql.Error, password: str | None) -> TargetDatabaseError:
    _, text = error_details(error)
    if UNREACHABLE_MARKER in text:
        return TargetDatabaseError(clean_message(text), "connection_failed")
    if UNKNOWN_DATABASE_MARKER in text:
        return TargetDatabaseError(clean_message(text), "database_not_found")
    return TargetDatabaseError(clean_message(text), login_error_code(password))

def to_query_error(error: pymssql.Error) -> TargetDatabaseError:
    number, text = error_details(error)
    if TIMEOUT_MARKER in text:
        return TargetTimeoutError(clean_message(text))
    return TargetDatabaseError(clean_message(text), error_code_for(number, ERROR_NUMBERS_BY_CODE))

def fetch_rows(cursor: pymssql.Cursor, query: str) -> list[Row]:
    cursor.execute(query)
    return list(cursor.fetchall())

@dataclass(frozen=True)
class SqlServerAdapter:
    target: ConnectionTarget

    @contextmanager
    def connect(self) -> Iterator[pymssql.Connection]:
        try:
            connection = pymssql.connect(
                server=self.target.host,
                port=str(self.target.port),
                user=self.target.username,
                password=self.target.password,
                database=self.target.database_name,
                login_timeout=settings.target_connect_timeout_seconds,
                timeout=settings.query_timeout_seconds,
                autocommit=False
            )
        except pymssql.Error as error:
            raise to_connection_error(error, self.target.password) from error
        try:
            yield connection
        except pymssql.Error as error:
            raise to_query_error(error) from error
        finally:
            connection.close()

    def test(self) -> str:
        with self.connect() as connection:
            cursor = connection.cursor()
            cursor.execute(SELECT_VERSION)
            return cursor.fetchone()[0].splitlines()[0].strip()

    def read_catalog(self) -> Catalog:
        with self.connect() as connection:
            cursor = connection.cursor(as_dict=True)
            cursor.execute(SELECT_SEARCH_PATH)
            schema_name = cursor.fetchone()["schema_name"]
            return build_catalog(
                [schema_name],
                fetch_rows(cursor, SELECT_TABLES),
                fetch_rows(cursor, SELECT_COLUMNS),
                fetch_rows(cursor, SELECT_KEY_COLUMNS),
                fetch_rows(cursor, SELECT_FOREIGN_KEY_COLUMNS)
            )

    def execute(self, sql: str, max_rows: int) -> QueryResult:
        with self.connect() as connection:
            cursor = connection.cursor()
            cursor.execute(sql)
            columns = [ResultColumn(name=column[0], data_type=None) for column in cursor.description or []]
            rows = list(cursor.fetchmany(max_rows + 1)) if cursor.description else []
            if len(rows) <= max_rows:
                connection.rollback()
        return QueryResult(columns=columns, rows=rows[:max_rows], truncated=len(rows) > max_rows)

    def explain(self, sql: str) -> str:
        with self.connect() as connection:
            cursor = connection.cursor()
            cursor.execute(SHOWPLAN_ON)
            cursor.execute(sql)
            cursor.fetchall()
            lines: list[str] = []
            while cursor.nextset():
                lines.extend(text.rstrip() for (text,) in cursor.fetchall())
            cursor.execute(SHOWPLAN_OFF)
        return PLAN_LINE_SEPARATOR.join(lines)
