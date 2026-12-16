import time
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol
from ..catalog.schemas import Catalog

MILLISECONDS_PER_SECOND = 1000

ErrorCode = Literal[
    "password_required",
    "authentication_failed",
    "host_not_found",
    "connection_failed",
    "database_not_found",
    "permission_denied",
    "unknown_object",
    "syntax_error",
    "read_only",
    "sensitive_column",
    "query_timeout",
    "database_error"
]

class TargetDatabaseError(Exception):
    def __init__(self, message: str, code: ErrorCode = "database_error") -> None:
        super().__init__(message)
        self.message = message
        self.code = code

class TargetTimeoutError(TargetDatabaseError):
    def __init__(self, message: str) -> None:
        super().__init__(message, "query_timeout")

@dataclass(frozen=True)
class ConnectionTarget:
    database_type: str
    host: str | None
    port: int | None
    database_name: str
    username: str | None
    password: str | None = field(repr=False)

@dataclass(frozen=True)
class ResultColumn:
    name: str
    data_type: str | None

@dataclass(frozen=True)
class QueryResult:
    columns: list[ResultColumn]
    rows: list[tuple[Any, ...]]
    truncated: bool

class DatabaseAdapter(Protocol):
    def test(self) -> str: ...
    def read_catalog(self) -> Catalog: ...
    def execute(self, sql: str, max_rows: int) -> QueryResult: ...
    def explain(self, sql: str) -> str: ...

def login_error_code(password: str | None) -> ErrorCode:
    return "authentication_failed" if password else "password_required"

def error_code_for(number: int | None, numbers_by_code: dict[ErrorCode, tuple[int, ...]]) -> ErrorCode:
    return next((code for code, numbers in numbers_by_code.items() if number in numbers), "database_error")

def elapsed_ms(started_at: float) -> int:
    return round((time.perf_counter() - started_at) * MILLISECONDS_PER_SECOND)
