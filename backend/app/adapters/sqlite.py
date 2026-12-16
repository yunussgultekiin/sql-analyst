import sqlite3
import time
from collections import defaultdict
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from urllib.parse import quote
from ..catalog.schemas import Catalog, CatalogColumn, CatalogForeignKey, CatalogTable
from ..settings import settings
from .protocol import ConnectionTarget, ErrorCode, QueryResult, ResultColumn, TargetDatabaseError, TargetTimeoutError

SCHEMA_NAME = "main"
READ_ONLY_URI = "file:{path}?mode=ro"
PROGRESS_HANDLER_INSTRUCTIONS = 1000
FOREIGN_KEY_NAME = "fk_{table}_{key_id}"
INTERRUPTED_MESSAGE = "interrupted"
ERROR_CODES_BY_MARKER: dict[str, ErrorCode] = {
    "unable to open database file": "database_not_found",
    "file is not a database": "database_not_found",
    "no such": "unknown_object",
    "syntax error": "syntax_error"
}
PLAN_LINE_SEPARATOR = "\n"

ENABLE_QUERY_ONLY = "PRAGMA query_only = ON"
SELECT_SQLITE_VERSION = "SELECT sqlite_version()"
EXPLAIN_TEMPLATE = "EXPLAIN QUERY PLAN {statement}"
SELECT_TABLES = r"SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite\_%' ESCAPE '\' ORDER BY name"
SELECT_COLUMNS = 'SELECT cid, name, type, "notnull", pk FROM pragma_table_info(?) ORDER BY cid'
SELECT_UNIQUE_INDEXES = "SELECT name FROM pragma_index_list(?) WHERE \"unique\" = 1 AND origin <> 'pk' AND partial = 0 ORDER BY name"
SELECT_INDEX_COLUMNS = "SELECT name FROM pragma_index_info(?) ORDER BY seqno"
SELECT_FOREIGN_KEYS = 'SELECT id, "table", "from", "to" FROM pragma_foreign_key_list(?) ORDER BY id, seq'

ColumnRow = tuple[int, str, str, int, int]

def primary_key_columns(columns: list[ColumnRow]) -> list[str]:
    return [name for _, name, _, _, position in sorted(columns, key=lambda column: column[4]) if position > 0]

def read_unique_constraints(connection: sqlite3.Connection, table_name: str) -> list[list[str]]:
    constraints: list[list[str]] = []
    for (index_name,) in connection.execute(SELECT_UNIQUE_INDEXES, (table_name,)).fetchall():
        columns = [name for (name,) in connection.execute(SELECT_INDEX_COLUMNS, (index_name,))]
        if None in columns or columns in constraints:
            continue
        constraints.append(columns)
    return constraints

def read_foreign_keys(connection: sqlite3.Connection, table_name: str, primary_keys: dict[str, list[str]]) -> list[CatalogForeignKey]:
    grouped: defaultdict[int, list[tuple[str, str, str | None]]] = defaultdict(list)
    for key_id, parent_table, child_column, parent_column in connection.execute(SELECT_FOREIGN_KEYS, (table_name,)):
        grouped[key_id].append((parent_table, child_column, parent_column))
    return [build_foreign_key(table_name, key_id, pairs, primary_keys) for key_id, pairs in grouped.items()]

def build_foreign_key(
    table_name: str,
    key_id: int,
    pairs: list[tuple[str, str, str | None]],
    primary_keys: dict[str, list[str]]
) -> CatalogForeignKey:
    parent_table = pairs[0][0]
    referenced_columns = [parent_column for _, _, parent_column in pairs]
    if None in referenced_columns:
        referenced_columns = primary_keys.get(parent_table, [])
    return CatalogForeignKey(
        name=FOREIGN_KEY_NAME.format(table=table_name, key_id=key_id),
        columns=[child_column for _, child_column, _ in pairs],
        referenced_schema=SCHEMA_NAME,
        referenced_table=parent_table,
        referenced_columns=referenced_columns
    )

def to_target_error(error: sqlite3.Error) -> TargetDatabaseError:
    message = str(error)
    if message == INTERRUPTED_MESSAGE:
        return TargetTimeoutError(message)
    return TargetDatabaseError(message, next((code for marker, code in ERROR_CODES_BY_MARKER.items() if marker in message), "database_error"))

@dataclass(frozen=True)
class SqliteAdapter:
    target: ConnectionTarget

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        deadline = time.monotonic() + settings.query_timeout_seconds
        try:
            with closing(sqlite3.connect(READ_ONLY_URI.format(path=quote(self.target.database_name)), uri=True)) as connection:
                connection.set_progress_handler(lambda: time.monotonic() > deadline, PROGRESS_HANDLER_INSTRUCTIONS)
                connection.execute(ENABLE_QUERY_ONLY)
                yield connection
        except sqlite3.Error as error:
            raise to_target_error(error) from error

    def test(self) -> str:
        with self.connect() as connection:
            return connection.execute(SELECT_SQLITE_VERSION).fetchone()[0]

    def read_catalog(self) -> Catalog:
        with self.connect() as connection:
            table_names = [name for (name,) in connection.execute(SELECT_TABLES)]
            columns = {name: connection.execute(SELECT_COLUMNS, (name,)).fetchall() for name in table_names}
            primary_keys = {name: primary_key_columns(columns[name]) for name in table_names}
            return Catalog(search_path=[SCHEMA_NAME], tables=[
                CatalogTable(
                    schema_name=SCHEMA_NAME,
                    table_name=name,
                    estimated_row_count=None,
                    columns=[
                        CatalogColumn(name=column_name, data_type=data_type, is_nullable=not not_null, ordinal=cid + 1)
                        for cid, column_name, data_type, not_null, _ in columns[name]
                    ],
                    primary_key=primary_keys[name],
                    unique_constraints=read_unique_constraints(connection, name),
                    foreign_keys=read_foreign_keys(connection, name, primary_keys)
                )
                for name in table_names
            ])

    def execute(self, sql: str, max_rows: int) -> QueryResult:
        with self.connect() as connection:
            cursor = connection.execute(sql)
            columns = [ResultColumn(name=column[0], data_type=None) for column in cursor.description or []]
            rows = cursor.fetchmany(max_rows + 1)
        return QueryResult(columns=columns, rows=rows[:max_rows], truncated=len(rows) > max_rows)

    def explain(self, sql: str) -> str:
        with self.connect() as connection:
            rows = connection.execute(EXPLAIN_TEMPLATE.format(statement=sql)).fetchall()
        return PLAN_LINE_SEPARATOR.join(detail for _, _, _, detail in rows)
