from dataclasses import dataclass
import psycopg
from pgvector import Vector
from pgvector.psycopg import register_vector
from psycopg.rows import class_row
from ..settings import Settings

TABLE_CARD_LIMIT = 5
GLOSSARY_TERM_LIMIT = 5
EXAMPLE_QUERY_LIMIT = 3
CONNECT_TIMEOUT_SECONDS = 5

MODEL_FILTER = """
    JOIN app.embedding_model AS m ON m.embedding_model_id = e.embedding_model_id
    WHERE s.connection_profile_id = %(connection_id)s
      AND m.provider = %(provider)s
      AND m.name = %(model)s
    ORDER BY e.embedding <=> %(vector)s
    LIMIT %(limit)s
"""

SEARCH_TABLE_CARDS = """
    SELECT s.schema_name, s.table_name, s.summary, s.grain
    FROM app.table_card AS s
    JOIN app.table_card_embedding AS e ON e.table_card_id = s.table_card_id""" + MODEL_FILTER

SEARCH_GLOSSARY_TERMS = """
    SELECT s.term, s.definition, s.sql_expression
    FROM app.glossary_term AS s
    JOIN app.glossary_term_embedding AS e ON e.glossary_term_id = s.glossary_term_id""" + MODEL_FILTER

SEARCH_EXAMPLE_QUERIES = """
    SELECT s.question, s.sql_text
    FROM app.example_query AS s
    JOIN app.example_query_embedding AS e ON e.example_query_id = s.example_query_id""" + MODEL_FILTER

@dataclass(frozen=True)
class TableCard:
    schema_name: str
    table_name: str
    summary: str
    grain: str

@dataclass(frozen=True)
class GlossaryTerm:
    term: str
    definition: str
    sql_expression: str | None

@dataclass(frozen=True)
class ExampleQuery:
    question: str
    sql_text: str

@dataclass(frozen=True)
class SemanticContext:
    table_cards: list[TableCard]
    glossary_terms: list[GlossaryTerm]
    example_queries: list[ExampleQuery]

@dataclass(frozen=True)
class SemanticStore:
    settings: Settings

    def connect(self) -> psycopg.Connection:
        return psycopg.connect(
            host=self.settings.app_db_host,
            port=self.settings.app_db_port,
            dbname=self.settings.app_db_name,
            user=self.settings.app_db_agent_user,
            password=self.settings.app_db_agent_password.get_secret_value(),
            connect_timeout=CONNECT_TIMEOUT_SECONDS
        )

    def search(self, connection_id: int, provider: str, model: str, vector: list[float]) -> SemanticContext:
        parameters = {"connection_id": connection_id, "provider": provider, "model": model, "vector": Vector(vector)}
        with self.connect() as connection:
            register_vector(connection)
            with connection.cursor(row_factory=class_row(TableCard)) as cursor:
                table_cards = cursor.execute(SEARCH_TABLE_CARDS, parameters | {"limit": TABLE_CARD_LIMIT}).fetchall()
            with connection.cursor(row_factory=class_row(GlossaryTerm)) as cursor:
                glossary_terms = cursor.execute(SEARCH_GLOSSARY_TERMS, parameters | {"limit": GLOSSARY_TERM_LIMIT}).fetchall()
            with connection.cursor(row_factory=class_row(ExampleQuery)) as cursor:
                example_queries = cursor.execute(SEARCH_EXAMPLE_QUERIES, parameters | {"limit": EXAMPLE_QUERY_LIMIT}).fetchall()
        return SemanticContext(table_cards=table_cards, glossary_terms=glossary_terms, example_queries=example_queries)
