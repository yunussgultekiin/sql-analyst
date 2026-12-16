import re
from collections import defaultdict
from dataclasses import dataclass
from ..catalog.schemas import Catalog, CatalogColumn, CatalogTable, ColumnReference

MAX_CARD_COLUMNS = 60
TABLE_NAME = "{schema}.{table}"
TABLE_SENTENCE = "Table {name}."
COLUMNS_SENTENCE = "Columns: {columns}."
MORE_COLUMNS = "and {count} more columns"
REFERENCED_BY_SENTENCE = "Referenced by: {tables}."
COLUMN_TEMPLATE = "{name} ({details})"
PRIMARY_KEY_DETAIL = "primary key"
REFERENCES_DETAIL = "references {table}"
SENSITIVE_DETAIL = "sensitive"
VALUES_DETAIL = "{details}; values: {values}"
GRAIN_TEMPLATE = "One row per {columns}."
NO_PRIMARY_KEY_GRAIN = "No primary key; grain unknown."
LIST_SEPARATOR = ", "
LAST_ITEM_SEPARATOR = " and "
SENTENCE_SEPARATOR = " "
SENSITIVE_NAME_PATTERNS = (
    "email",
    "e_mail",
    "phone",
    "mobile",
    "gsm",
    "telefon",
    "password",
    "passwd",
    "secret",
    "token",
    "api_key",
    "tc_kimlik",
    "tckn",
    "national_id",
    "ssn",
    "iban",
    "card_number",
    "credit_card",
    "cvv"
)
TOKEN_ONLY_MAX_LENGTH = 4
TOKEN_SEPARATOR = "_"
LOWER_TO_UPPER = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
ACRONYM_TO_WORD = re.compile(r"(?<=[A-Z])(?=[A-Z][a-z])")
NON_ALPHANUMERIC = re.compile(r"[^a-z0-9]")

ColumnValues = dict[ColumnReference, list[str]]

@dataclass(frozen=True)
class GeneratedCard:
    schema_name: str
    table_name: str
    summary: str
    grain: str
    estimated_row_count: int | None

def qualified_name(schema_name: str, table_name: str) -> str:
    return TABLE_NAME.format(schema=schema_name, table=table_name)

def join_names(names: list[str]) -> str:
    if len(names) == 1:
        return names[0]
    return LIST_SEPARATOR.join(names[:-1]) + LAST_ITEM_SEPARATOR + names[-1]

def table_grain(table: CatalogTable) -> str:
    if not table.primary_key:
        return NO_PRIMARY_KEY_GRAIN
    return GRAIN_TEMPLATE.format(columns=join_names(table.primary_key))

def describe_column(table: CatalogTable, column: CatalogColumn, values: list[str] | None, sensitive: bool) -> str:
    details = [column.data_type]
    if column.name in table.primary_key:
        details.append(PRIMARY_KEY_DETAIL)
    details.extend(
        REFERENCES_DETAIL.format(table=qualified_name(key.referenced_schema, key.referenced_table))
        for key in table.foreign_keys
        if column.name in key.columns
    )
    if sensitive:
        details.append(SENSITIVE_DETAIL)
    text = LIST_SEPARATOR.join(details)
    if values and not sensitive:
        text = VALUES_DETAIL.format(details=text, values=LIST_SEPARATOR.join(values))
    return COLUMN_TEMPLATE.format(name=column.name, details=text)

def table_summary(table: CatalogTable, referenced_by: list[str], values: ColumnValues, sensitive_columns: set[ColumnReference]) -> str:
    sentences = [TABLE_SENTENCE.format(name=qualified_name(table.schema_name, table.table_name))]
    described = [
        describe_column(
            table,
            column,
            values.get((table.schema_name, table.table_name, column.name)),
            (table.schema_name, table.table_name, column.name) in sensitive_columns
        )
        for column in table.columns[:MAX_CARD_COLUMNS]
    ]
    hidden_count = len(table.columns) - MAX_CARD_COLUMNS
    if hidden_count > 0:
        described.append(MORE_COLUMNS.format(count=hidden_count))
    if described:
        sentences.append(COLUMNS_SENTENCE.format(columns=LIST_SEPARATOR.join(described)))
    if referenced_by:
        sentences.append(REFERENCED_BY_SENTENCE.format(tables=LIST_SEPARATOR.join(referenced_by)))
    return SENTENCE_SEPARATOR.join(sentences)

def referencing_tables(catalog: Catalog) -> dict[str, list[str]]:
    referenced: defaultdict[str, set[str]] = defaultdict(set)
    for table in catalog.tables:
        for key in table.foreign_keys:
            referenced[qualified_name(key.referenced_schema, key.referenced_table)].add(qualified_name(table.schema_name, table.table_name))
    return {name: sorted(tables) for name, tables in referenced.items()}

def generate_card(table: CatalogTable, referenced_by: list[str], values: ColumnValues, sensitive_columns: set[ColumnReference]) -> GeneratedCard:
    return GeneratedCard(
        schema_name=table.schema_name,
        table_name=table.table_name,
        summary=table_summary(table, referenced_by, values, sensitive_columns),
        grain=table_grain(table),
        estimated_row_count=table.estimated_row_count
    )

def normalize_column_name(name: str) -> str:
    split = ACRONYM_TO_WORD.sub(TOKEN_SEPARATOR, LOWER_TO_UPPER.sub(TOKEN_SEPARATOR, name))
    return NON_ALPHANUMERIC.sub(TOKEN_SEPARATOR, split.lower())

def matches_pattern(normalized: str, tokens: set[str], pattern: str) -> bool:
    if len(pattern) <= TOKEN_ONLY_MAX_LENGTH:
        return pattern in tokens
    return pattern in normalized

def is_sensitive_name(name: str) -> bool:
    normalized = normalize_column_name(name)
    tokens = set(normalized.split(TOKEN_SEPARATOR))
    return any(matches_pattern(normalized, tokens, pattern) for pattern in SENSITIVE_NAME_PATTERNS)

def detect_sensitive_columns(catalog: Catalog) -> set[ColumnReference]:
    return {
        (table.schema_name, table.table_name, column.name)
        for table in catalog.tables
        for column in table.columns
        if is_sensitive_name(column.name)
    }
