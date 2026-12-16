from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal
from time import perf_counter
from typing import Any
from uuid import UUID
from ..adapters.protocol import DatabaseAdapter, ErrorCode, QueryResult, TargetDatabaseError, TargetTimeoutError, elapsed_ms
from ..analysis.analyzer import analyze_result
from ..analysis.schemas import AnalysisResult
from ..analysis.texts import Language
from ..catalog.schemas import Catalog, ColumnReference
from .schemas import QuerySource, QueryStatus, ValidationResponse
from .validator import (
    EXPLAIN_COST,
    KNOWN_OBJECTS,
    READ_ONLY,
    ROW_LIMIT,
    SENSITIVE_COLUMNS,
    SINGLE_STATEMENT,
    RuleResult,
    check_references,
    check_statement
)

PLAN_CHECKED = "Query plan checked"
PLAN_FAILED = "Query plan could not be checked"
RETURNED_ROWS = "Returned {count} {rows}"
RESULT_TRUNCATED = "Result truncated to the first {max_rows} rows"
REJECTION_CODES: dict[str, ErrorCode] = {
    SINGLE_STATEMENT: "syntax_error",
    READ_ONLY: "read_only",
    KNOWN_OBJECTS: "unknown_object",
    SENSITIVE_COLUMNS: "sensitive_column"
}

STATUS_ERROR_CODES: dict[QueryStatus, ErrorCode] = {"failed": "database_error", "timed_out": "query_timeout"}

@dataclass(frozen=True)
class PlanOutcome:
    status: QueryStatus | None
    validations: list[RuleResult]
    plan: str | None
    error_message: str | None
    error_code: ErrorCode | None

@dataclass(frozen=True)
class QueryOutcome:
    status: QueryStatus
    validations: list[RuleResult]
    plan: str | None
    result: QueryResult | None
    duration_ms: int | None
    error_message: str | None
    error_code: ErrorCode | None
    analysis: AnalysisResult | None

def to_json_value(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (date, datetime, time)):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, bytes):
        return value.hex()
    return value

def to_json_rows(rows: list[tuple[Any, ...]]) -> list[list[Any]]:
    return [[to_json_value(value) for value in row] for row in rows]

def error_status(error: TargetDatabaseError) -> QueryStatus:
    return "timed_out" if isinstance(error, TargetTimeoutError) else "failed"

def rejected(validations: list[RuleResult]) -> PlanOutcome:
    failure = next(result for result in validations if not result.passed)
    return PlanOutcome(
        status="rejected",
        validations=validations,
        plan=None,
        error_message=failure.message,
        error_code=REJECTION_CODES[failure.rule_code]
    )

def target_failure(error: TargetDatabaseError, validations: list[RuleResult]) -> PlanOutcome:
    return PlanOutcome(status=error_status(error), validations=validations, plan=None, error_message=error.message, error_code=error.code)

def history_error_code(status: QueryStatus, validations: list[ValidationResponse]) -> ErrorCode | None:
    if status != "rejected":
        return STATUS_ERROR_CODES.get(status)
    failed_rules = [validation.rule_code for validation in validations if not validation.passed]
    return next((REJECTION_CODES[rule] for rule in failed_rules if rule in REJECTION_CODES), "database_error")

def to_validation_responses(results: list[RuleResult]) -> list[ValidationResponse]:
    return [ValidationResponse(rule_code=result.rule_code, passed=result.passed, message=result.message) for result in results]

def validate_query(
    adapter: DatabaseAdapter,
    sql: str,
    dialect: str,
    sensitive_columns: set[ColumnReference],
    source: QuerySource,
    catalog: Catalog | None = None
) -> PlanOutcome:
    statement_stage = check_statement(sql, dialect)
    if not statement_stage.passed:
        return rejected(statement_stage.results)
    try:
        catalog = catalog or adapter.read_catalog()
    except TargetDatabaseError as error:
        return target_failure(error, statement_stage.results)
    reference_stage = check_references(statement_stage.statement, dialect, catalog, sensitive_columns, source)
    validations = statement_stage.results + reference_stage.results
    if not reference_stage.passed:
        return rejected(validations)
    return PlanOutcome(status=None, validations=validations, plan=None, error_message=None, error_code=None)

def plan_query(
    adapter: DatabaseAdapter,
    sql: str,
    dialect: str,
    sensitive_columns: set[ColumnReference],
    source: QuerySource,
    catalog: Catalog | None = None
) -> PlanOutcome:
    validated = validate_query(adapter, sql, dialect, sensitive_columns, source, catalog)
    if validated.status is not None:
        return validated
    validations = validated.validations
    try:
        plan = adapter.explain(sql)
    except TargetDatabaseError as error:
        return target_failure(error, [*validations, RuleResult(EXPLAIN_COST, False, PLAN_FAILED)])
    explained = RuleResult(EXPLAIN_COST, True, PLAN_CHECKED)
    return PlanOutcome(status=None, validations=[*validations, explained], plan=plan, error_message=None, error_code=None)

def row_limit_result(result: QueryResult, max_rows: int) -> RuleResult:
    if result.truncated:
        return RuleResult(ROW_LIMIT, False, RESULT_TRUNCATED.format(max_rows=max_rows))
    count = len(result.rows)
    return RuleResult(ROW_LIMIT, True, RETURNED_ROWS.format(count=count, rows="row" if count == 1 else "rows"))

def run_query(
    adapter: DatabaseAdapter,
    sql: str,
    dialect: str,
    sensitive_columns: set[ColumnReference],
    source: QuerySource,
    max_rows: int,
    language: Language
) -> QueryOutcome:
    planned = plan_query(adapter, sql, dialect, sensitive_columns, source)
    if planned.status is not None:
        return QueryOutcome(
            status=planned.status,
            validations=planned.validations,
            plan=None,
            result=None,
            duration_ms=None,
            error_message=planned.error_message,
            error_code=planned.error_code,
            analysis=None
        )
    started_at = perf_counter()
    try:
        result = adapter.execute(sql, max_rows)
    except TargetDatabaseError as error:
        return QueryOutcome(
            status=error_status(error),
            validations=planned.validations,
            plan=planned.plan,
            result=None,
            duration_ms=elapsed_ms(started_at),
            error_message=error.message,
            error_code=error.code,
            analysis=None
        )
    duration_ms = elapsed_ms(started_at)
    return QueryOutcome(
        status="succeeded",
        validations=[*planned.validations, row_limit_result(result, max_rows)],
        plan=planned.plan,
        result=result,
        duration_ms=duration_ms,
        error_message=None,
        error_code=None,
        analysis=analyze_result(result, language)
    )
