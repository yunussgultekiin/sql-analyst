import re
from collections import defaultdict
from dataclasses import dataclass
import sqlglot
from sqlglot import exp
from sqlglot.dialects.dialect import Dialect, NormalizationStrategy
from sqlglot.errors import ParseError, SqlglotError, TokenError
from sqlglot.optimizer.normalize_identifiers import normalize_identifiers
from sqlglot.optimizer.qualify import qualify
from sqlglot.optimizer.scope import traverse_scope
from sqlglot.schema import MappingSchema
from ..catalog.schemas import Catalog, CatalogTable, ColumnReference
from .schemas import QuerySource

SINGLE_STATEMENT = "single_statement"
READ_ONLY = "read_only"
KNOWN_OBJECTS = "known_objects"
SENSITIVE_COLUMNS = "sensitive_columns"
EXPLAIN_COST = "explain_cost"
ROW_LIMIT = "row_limit"

EXACTLY_ONE_STATEMENT = "Exactly one statement"
EMPTY_STATEMENT = "Query is empty"
MULTIPLE_STATEMENTS = "Expected exactly one statement, found {count}"
READ_ONLY_STATEMENT = "Statement is a read-only SELECT"
NOT_A_SELECT = "Only SELECT statements are allowed, found {kind}"
FORBIDDEN_NODE = "{kind} is not allowed in a read-only query"
FORBIDDEN_FUNCTION = "Function {name} is not allowed"
ALL_OBJECTS_KNOWN = "All referenced tables and columns exist"
UNKNOWN_TABLE = "Table {name} does not exist or is not accessible"
NOT_IN_SEARCH_PATH = "Table {name} not found in search path; did you mean {candidates}?"
CANDIDATE_SEPARATOR = ", "
TERMINAL_CODES = re.compile(r"\x1b\[[\d;]*m")
MAX_TABLE_CANDIDATES = 3
NO_SENSITIVE_COLUMNS = "No sensitive columns referenced"
SENSITIVE_COLUMN_REFERENCED = "Column {schema}.{table}.{column} is flagged as sensitive"
NOT_CHECKED_FOR_MANUAL = "Not checked for manual queries"

FORBIDDEN_NODES: tuple[type[exp.Expression], ...] = (
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Merge,
    exp.Create,
    exp.Drop,
    exp.Alter,
    exp.TruncateTable,
    exp.Command,
    exp.Grant,
    exp.Revoke,
    exp.Copy,
    exp.Set,
    exp.Into,
    exp.Lock
)
FORBIDDEN_FUNCTIONS = frozenset({
    "pg_sleep",
    "pg_read_file",
    "pg_read_binary_file",
    "pg_ls_dir",
    "lo_import",
    "lo_export",
    "dblink",
    "pg_terminate_backend",
    "pg_cancel_backend",
    "set_config",
    "nextval",
    "setval",
    "sleep",
    "benchmark",
    "load_file",
    "load_extension",
    "xp_cmdshell",
    "openrowset",
    "opendatasource"
})

@dataclass(frozen=True)
class RuleResult:
    rule_code: str
    passed: bool
    message: str

@dataclass(frozen=True)
class StatementCheck:
    result: RuleResult
    statement: exp.Expression | None

@dataclass(frozen=True)
class ValidationStage:
    results: list[RuleResult]
    statement: exp.Expression | None

    @property
    def passed(self) -> bool:
        return all(result.passed for result in self.results)

def passed(rule_code: str, message: str) -> StatementCheck:
    return StatementCheck(RuleResult(rule_code, True, message), None)

def failed(rule_code: str, message: str) -> StatementCheck:
    return StatementCheck(RuleResult(rule_code, False, message), None)

def error_text(error: SqlglotError) -> str:
    return TERMINAL_CODES.sub("", str(error))

def check_single_statement(sql: str, dialect: str) -> StatementCheck:
    try:
        statements = [statement for statement in sqlglot.parse(sql, read=dialect) if statement is not None]
    except (ParseError, TokenError) as error:
        return failed(SINGLE_STATEMENT, error_text(error))
    if not statements:
        return failed(SINGLE_STATEMENT, EMPTY_STATEMENT)
    if len(statements) > 1:
        return failed(SINGLE_STATEMENT, MULTIPLE_STATEMENTS.format(count=len(statements)))
    return StatementCheck(RuleResult(SINGLE_STATEMENT, True, EXACTLY_ONE_STATEMENT), statements[0])

def function_name(function: exp.Func) -> str:
    return (function.name if isinstance(function, exp.Anonymous) else function.sql_name()).lower()

def check_read_only(statement: exp.Expression) -> StatementCheck:
    if not isinstance(statement, (exp.Select, exp.SetOperation)):
        return failed(READ_ONLY, NOT_A_SELECT.format(kind=type(statement).__name__))
    for node in statement.walk():
        if isinstance(node, FORBIDDEN_NODES):
            return failed(READ_ONLY, FORBIDDEN_NODE.format(kind=type(node).__name__))
        if isinstance(node, exp.Func) and function_name(node) in FORBIDDEN_FUNCTIONS:
            return failed(READ_ONLY, FORBIDDEN_FUNCTION.format(name=function_name(node)))
    return passed(READ_ONLY, READ_ONLY_STATEMENT)

def schemas_by_table(catalog: Catalog) -> defaultdict[str, list[str]]:
    schemas: defaultdict[str, list[str]] = defaultdict(list)
    for table in catalog.tables:
        schemas[table.table_name].append(table.schema_name)
    return schemas

def resolve_table(table: exp.Table, schemas: defaultdict[str, list[str]], search_path: list[str]) -> str | None:
    candidates = schemas.get(table.name, [])
    if table.db:
        return None if table.db in candidates else UNKNOWN_TABLE.format(name=f"{table.db}.{table.name}")
    resolved = next((schema for schema in search_path if schema in candidates), None)
    if resolved is not None:
        table.set("db", exp.to_identifier(resolved))
        return None
    if not candidates:
        return UNKNOWN_TABLE.format(name=table.name)
    names = sorted(f"{schema}.{table.name}" for schema in candidates)[:MAX_TABLE_CANDIDATES]
    return NOT_IN_SEARCH_PATH.format(name=table.name, candidates=CANDIDATE_SEPARATOR.join(names))

def catalog_schema(catalog: Catalog, dialect: str) -> MappingSchema:
    mapping: defaultdict[str, dict[str, dict[str, str]]] = defaultdict(dict)
    for table in catalog.tables:
        mapping[table.schema_name][table.table_name] = {column.name: column.data_type or "unknown" for column in table.columns}
    return MappingSchema(dict(mapping), dialect=dialect, normalize=False)

def check_known_objects(statement: exp.Expression, dialect: str, catalog: Catalog) -> StatementCheck:
    normalized = normalize_identifiers(statement.copy(), dialect=dialect)
    cte_names = {cte.alias for cte in normalized.find_all(exp.CTE)}
    schemas = schemas_by_table(catalog)
    for table in normalized.find_all(exp.Table):
        if not table.name or (not table.db and table.name in cte_names):
            continue
        problem = resolve_table(table, schemas, catalog.search_path)
        if problem is not None:
            return failed(KNOWN_OBJECTS, problem)
    try:
        qualified = qualify(normalized, schema=catalog_schema(catalog, dialect), dialect=dialect, validate_qualify_columns=True)
    except SqlglotError as error:
        return failed(KNOWN_OBJECTS, error_text(error))
    return StatementCheck(RuleResult(KNOWN_OBJECTS, True, ALL_OBJECTS_KNOWN), qualified)

def referenced_columns(statement: exp.Expression) -> list[ColumnReference]:
    references: list[ColumnReference] = []
    for scope in traverse_scope(statement):
        for column in scope.columns:
            source = scope.sources.get(column.table)
            if isinstance(source, exp.Table):
                references.append((source.db, source.name, column.name))
    return references

def check_sensitive_columns(statement: exp.Expression, sensitive_columns: set[ColumnReference], source: QuerySource) -> StatementCheck:
    if source == "manual":
        return passed(SENSITIVE_COLUMNS, NOT_CHECKED_FOR_MANUAL)
    for schema, table, column in referenced_columns(statement):
        if (schema, table, column) in sensitive_columns:
            return failed(SENSITIVE_COLUMNS, SENSITIVE_COLUMN_REFERENCED.format(schema=schema, table=table, column=column))
    return passed(SENSITIVE_COLUMNS, NO_SENSITIVE_COLUMNS)

def is_case_insensitive(dialect: str) -> bool:
    return Dialect.get_or_raise(dialect).NORMALIZATION_STRATEGY is NormalizationStrategy.CASE_INSENSITIVE

def fold_table(table: CatalogTable) -> CatalogTable:
    return table.model_copy(update={
        "schema_name": table.schema_name.lower(),
        "table_name": table.table_name.lower(),
        "columns": [column.model_copy(update={"name": column.name.lower()}) for column in table.columns]
    })

def fold_catalog(catalog: Catalog) -> Catalog:
    return Catalog(search_path=[schema.lower() for schema in catalog.search_path], tables=[fold_table(table) for table in catalog.tables])

def fold_references(references: set[ColumnReference]) -> set[ColumnReference]:
    return {(schema.lower(), table.lower(), column.lower()) for schema, table, column in references}

def check_statement(sql: str, dialect: str) -> ValidationStage:
    single = check_single_statement(sql, dialect)
    if not single.result.passed:
        return ValidationStage([single.result], None)
    read_only = check_read_only(single.statement)
    return ValidationStage([single.result, read_only.result], single.statement)

def check_references(
    statement: exp.Expression,
    dialect: str,
    catalog: Catalog,
    sensitive_columns: set[ColumnReference],
    source: QuerySource
) -> ValidationStage:
    if is_case_insensitive(dialect):
        catalog = fold_catalog(catalog)
        sensitive_columns = fold_references(sensitive_columns)
    known = check_known_objects(statement, dialect, catalog)
    if not known.result.passed:
        return ValidationStage([known.result], None)
    sensitive = check_sensitive_columns(known.statement, sensitive_columns, source)
    return ValidationStage([known.result, sensitive.result], known.statement)
