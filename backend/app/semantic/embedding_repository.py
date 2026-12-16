from dataclasses import dataclass
from typing import Literal
from pgvector import Vector
from pgvector.psycopg import register_vector
from psycopg import Connection
from psycopg import sql as psycopg_sql
from psycopg.rows import class_row
from ..agent.embedding import EMBEDDING_DIMENSIONS

DocumentKind = Literal["table_card", "glossary_term", "example_query"]

DOCUMENT_KINDS: tuple[DocumentKind, ...] = ("table_card", "glossary_term", "example_query")

SELECT_TABLE_CARDS = """
    SELECT table_card_id, schema_name, table_name, summary, grain
    FROM app.table_card
    WHERE connection_profile_id = %s
    ORDER BY table_card_id
"""

SELECT_GLOSSARY_TERMS = """
    SELECT glossary_term_id, term, definition
    FROM app.glossary_term
    WHERE connection_profile_id = %s
    ORDER BY glossary_term_id
"""

SELECT_EXAMPLE_QUERIES = """
    SELECT example_query_id, question
    FROM app.example_query
    WHERE connection_profile_id = %s
    ORDER BY example_query_id
"""

INSERT_EXAMPLE_QUERY = """
    INSERT INTO app.example_query (connection_profile_id, question, sql_text)
    VALUES (%s, %s, %s)
    RETURNING example_query_id
"""

UPSERT_EMBEDDING_MODEL = """
    INSERT INTO app.embedding_model (provider, name, dimensions, distance_metric)
    VALUES (%s, %s, %s, 'cosine')
    ON CONFLICT (provider, name) DO UPDATE SET dimensions = EXCLUDED.dimensions
    RETURNING embedding_model_id
"""

UPSERT_EMBEDDING = psycopg_sql.SQL("""
    INSERT INTO app.{embedding_table} ({key}, embedding_model_id, embedding)
    VALUES (%s, %s, %s)
    ON CONFLICT ({key}, embedding_model_id) DO UPDATE SET embedding = EXCLUDED.embedding, embedded_at = now()
""")

def upsert_embedding_statement(kind: DocumentKind) -> psycopg_sql.Composed:
    return UPSERT_EMBEDDING.format(embedding_table=psycopg_sql.Identifier(f"{kind}_embedding"), key=psycopg_sql.Identifier(f"{kind}_id"))

@dataclass(frozen=True)
class TableCardSource:
    table_card_id: int
    schema_name: str
    table_name: str
    summary: str
    grain: str

@dataclass(frozen=True)
class GlossaryTermSource:
    glossary_term_id: int
    term: str
    definition: str

@dataclass(frozen=True)
class ExampleQuerySource:
    example_query_id: int
    question: str

@dataclass(frozen=True)
class EmbeddedDocument:
    kind: DocumentKind
    source_id: int
    vector: list[float]

@dataclass(frozen=True)
class EmbeddingRepository:
    connection: Connection

    def list_table_cards(self, connection_id: int) -> list[TableCardSource]:
        with self.connection.cursor(row_factory=class_row(TableCardSource)) as cursor:
            return cursor.execute(SELECT_TABLE_CARDS, (connection_id,)).fetchall()

    def list_glossary_terms(self, connection_id: int) -> list[GlossaryTermSource]:
        with self.connection.cursor(row_factory=class_row(GlossaryTermSource)) as cursor:
            return cursor.execute(SELECT_GLOSSARY_TERMS, (connection_id,)).fetchall()

    def list_example_queries(self, connection_id: int) -> list[ExampleQuerySource]:
        with self.connection.cursor(row_factory=class_row(ExampleQuerySource)) as cursor:
            return cursor.execute(SELECT_EXAMPLE_QUERIES, (connection_id,)).fetchall()

    def insert_example_query(self, connection_id: int, question: str, sql_text: str) -> int:
        with self.connection.transaction():
            return self.connection.execute(INSERT_EXAMPLE_QUERY, (connection_id, question, sql_text)).fetchone()[0]

    def write_embeddings(self, provider: str, model: str, documents: list[EmbeddedDocument]) -> None:
        register_vector(self.connection)
        model_id = self.connection.execute(UPSERT_EMBEDDING_MODEL, (provider, model, EMBEDDING_DIMENSIONS)).fetchone()[0]
        with self.connection.cursor() as cursor:
            for kind in DOCUMENT_KINDS:
                rows = [(document.source_id, model_id, Vector(document.vector)) for document in documents if document.kind == kind]
                cursor.executemany(upsert_embedding_statement(kind), rows)

    def add_embeddings(self, provider: str, model: str, documents: list[EmbeddedDocument]) -> None:
        with self.connection.transaction():
            self.write_embeddings(provider, model, documents)
