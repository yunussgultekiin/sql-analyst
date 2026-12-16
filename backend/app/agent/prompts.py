from dataclasses import dataclass
from typing import Literal, Self
from pydantic import BaseModel, ValidationError, model_validator
from ..catalog.schemas import CatalogForeignKey
from .errors import InvalidGenerationError
from .schemas import PreviousTurn
from .semantic import SemanticContext
from .tools import ContextColumn, ContextTable

LANGUAGE_NAMES = {"tr": "Turkish", "en": "English"}
SECTION_SEPARATOR = "\n\n"
LINE_SEPARATOR = "\n"
LIST_SEPARATOR = ", "
JSON_OBJECT_START = "{"
JSON_OBJECT_END = "}"
MISSING_SQL = "kind is sql but sql is empty"
MISSING_MESSAGE = "kind is {kind} but message is empty"
NO_JSON_OBJECT = "The reply does not contain a JSON object."
INVALID_REPLY = "The reply does not match the required JSON format: {errors}"
ERROR_SEPARATOR = "; "
PREVIOUS_TURNS_HEADING = (
    "Previous turns of this conversation, oldest first. If the question follows up on them, keep their filters unless it changes them. "
    "If it starts a new topic, ignore them."
)
NO_PREVIOUS_SQL = "none, the question needed a clarification"

SYSTEM_PROMPT = """You are a SQL analyst. Turn the user's question into exactly one read-only SQL query for the given dialect.
Rules:
- Write a single SELECT statement. WITH and UNION are allowed.
- Never write INSERT, UPDATE, DELETE, MERGE, DDL, GRANT, SELECT INTO, FOR UPDATE or procedure calls.
- If the question asks to change data or the schema, reply with kind "refusal".
- Use only the tables and columns listed under Schema and always qualify tables with their schema name.
- Never use a column marked SENSITIVE, not even in WHERE or JOIN. If the question needs one, reply with kind "refusal".
- If the question is ambiguous and the schema cannot resolve it, reply with kind "clarification" and ask one short question.
- Use the glossary definitions for business terms and follow the style of the example queries.
- Do not use SELECT *. Name the columns and give computed columns readable aliases.
Reply with one JSON object and nothing else:
{"kind": "sql" | "clarification" | "refusal", "sql": string | null, "tables_used": [string], "message": string | null}
- kind "sql": sql is the query, tables_used lists schema.table names.
- kind "clarification": message is the question for the user.
- kind "refusal": message explains why the question cannot be answered.
Write message in the language of the question."""

class Generation(BaseModel):
    kind: Literal["sql", "clarification", "refusal"]
    sql: str | None = None
    tables_used: list[str] = []
    message: str | None = None

    @model_validator(mode="after")
    def require_payload(self) -> Self:
        if self.kind == "sql" and not (self.sql or "").strip():
            raise ValueError(MISSING_SQL)
        if self.kind != "sql" and not (self.message or "").strip():
            raise ValueError(MISSING_MESSAGE.format(kind=self.kind))
        return self

@dataclass(frozen=True)
class PromptContext:
    tables: list[ContextTable]
    semantic: SemanticContext

@dataclass(frozen=True)
class PromptInput:
    question: str
    language: str
    dialect: str
    context: PromptContext
    previous_turns: list[PreviousTurn]
    sql: str | None
    issues: list[str]

def parse_generation(content: str) -> Generation:
    start = content.find(JSON_OBJECT_START)
    end = content.rfind(JSON_OBJECT_END)
    if start == -1 or end < start:
        raise InvalidGenerationError(NO_JSON_OBJECT)
    try:
        return Generation.model_validate_json(content[start:end + 1])
    except ValidationError as error:
        errors = ERROR_SEPARATOR.join(detail["msg"] for detail in error.errors())
        raise InvalidGenerationError(INVALID_REPLY.format(errors=errors)) from error

def column_line(column: ContextColumn) -> str:
    parts = [f"- {column.name} {column.data_type}"]
    if column.is_primary_key:
        parts.append("PRIMARY KEY")
    if column.nullable:
        parts.append("nullable")
    if column.is_sensitive:
        parts.append("SENSITIVE (never use)")
    if column.values:
        parts.append(f"values: {LIST_SEPARATOR.join(column.values)}")
    return " ".join(parts)

def foreign_key_line(foreign_key: CatalogForeignKey) -> str:
    columns = LIST_SEPARATOR.join(foreign_key.columns)
    referenced_columns = LIST_SEPARATOR.join(foreign_key.referenced_columns)
    return f"- ({columns}) -> {foreign_key.referenced_schema}.{foreign_key.referenced_table} ({referenced_columns})"

def table_block(table: ContextTable, context: SemanticContext) -> str:
    lines = [f"Table {table.schema_name}.{table.table_name}"]
    card = next((card for card in context.table_cards if (card.schema_name, card.table_name) == (table.schema_name, table.table_name)), None)
    if card is not None:
        lines.append(f"Description: {card.summary} Grain: {card.grain}")
    lines.append("Columns:")
    lines.extend(column_line(column) for column in table.columns)
    if table.foreign_keys:
        lines.append("Foreign keys:")
        lines.extend(foreign_key_line(foreign_key) for foreign_key in table.foreign_keys)
    return LINE_SEPARATOR.join(lines)

def glossary_section(context: SemanticContext) -> str | None:
    if not context.glossary_terms:
        return None
    lines = ["Glossary:"]
    lines.extend(f"- {term.term}: {term.definition} SQL: {term.sql_expression or 'none'}" for term in context.glossary_terms)
    return LINE_SEPARATOR.join(lines)

def examples_section(context: SemanticContext) -> str | None:
    if not context.example_queries:
        return None
    lines = ["Example queries:"]
    lines.extend(f"Question: {example.question}{LINE_SEPARATOR}SQL: {example.sql_text}" for example in context.example_queries)
    return LINE_SEPARATOR.join(lines)

def previous_turns_section(previous_turns: list[PreviousTurn]) -> str | None:
    if not previous_turns:
        return None
    lines = [PREVIOUS_TURNS_HEADING]
    lines.extend(f"Question: {turn.question}{LINE_SEPARATOR}SQL: {turn.sql or NO_PREVIOUS_SQL}" for turn in previous_turns)
    return LINE_SEPARATOR.join(lines)

def issues_section(sql: str | None, issues: list[str]) -> str | None:
    if not issues:
        return None
    lines = ["Your previous attempt was rejected. Fix it and reply again."]
    if sql:
        lines.append(f"Rejected SQL: {sql}")
    lines.append("Problems:")
    lines.extend(f"- {issue}" for issue in issues)
    return LINE_SEPARATOR.join(lines)

def build_user_prompt(prompt: PromptInput) -> str:
    schema = SECTION_SEPARATOR.join(table_block(table, prompt.context.semantic) for table in prompt.context.tables)
    sections = [
        f"SQL dialect: {prompt.dialect}{LINE_SEPARATOR}Question language: {LANGUAGE_NAMES[prompt.language]}",
        f"Schema:{LINE_SEPARATOR}{schema}",
        glossary_section(prompt.context.semantic),
        examples_section(prompt.context.semantic),
        previous_turns_section(prompt.previous_turns),
        issues_section(prompt.sql, prompt.issues),
        f"Question: {prompt.question}"
    ]
    return SECTION_SEPARATOR.join(section for section in sections if section is not None)
