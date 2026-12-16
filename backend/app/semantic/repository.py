from dataclasses import dataclass
from datetime import datetime
from psycopg import Connection
from psycopg.rows import class_row
from ..catalog.schemas import ColumnReference
from .generation import GeneratedCard

SELECT_SYNC_STATE = "SELECT semantic_synced_at FROM app.connection_profile WHERE connection_profile_id = %s"

LOCK_CONNECTION_PROFILE = "SELECT connection_profile_id FROM app.connection_profile WHERE connection_profile_id = %s FOR UPDATE"

SELECT_TABLE_CARDS = """
    SELECT table_card_id, schema_name, table_name, source
    FROM app.table_card
    WHERE connection_profile_id = %s
    ORDER BY table_card_id
"""

SELECT_SENSITIVE_COLUMNS = """
    SELECT sc.sensitive_column_id, tc.schema_name, tc.table_name, sc.column_name, sc.source
    FROM app.sensitive_column AS sc
    JOIN app.table_card AS tc USING (table_card_id)
    WHERE tc.connection_profile_id = %s
    ORDER BY sc.sensitive_column_id
"""

SELECT_EXAMPLE_QUESTIONS = """
    SELECT question
    FROM app.example_query
    WHERE connection_profile_id = %s
    ORDER BY example_query_id
    LIMIT %s
"""

UPSERT_GENERATED_CARD = """
    INSERT INTO app.table_card AS tc (connection_profile_id, schema_name, table_name, summary, grain, estimated_row_count, source)
    VALUES (%s, %s, %s, %s, %s, %s, 'generated')
    ON CONFLICT (connection_profile_id, schema_name, table_name) DO UPDATE
    SET summary = EXCLUDED.summary, grain = EXCLUDED.grain, estimated_row_count = EXCLUDED.estimated_row_count
    WHERE tc.source = 'generated'
      AND (tc.summary, tc.grain, tc.estimated_row_count) IS DISTINCT FROM (EXCLUDED.summary, EXCLUDED.grain, EXCLUDED.estimated_row_count)
"""

DELETE_GENERATED_CARDS = "DELETE FROM app.table_card WHERE table_card_id = ANY(%s) AND source = 'generated'"

INSERT_DETECTED_COLUMN = """
    INSERT INTO app.sensitive_column (table_card_id, column_name, sensitivity, reason, source)
    SELECT table_card_id, %s, 'personal_data', 'Detected by column name.', 'detected'
    FROM app.table_card
    WHERE connection_profile_id = %s AND schema_name = %s AND table_name = %s
    ON CONFLICT (table_card_id, column_name) DO NOTHING
"""

DELETE_DETECTED_COLUMNS = "DELETE FROM app.sensitive_column WHERE sensitive_column_id = ANY(%s) AND source = 'detected'"

UPDATE_SYNCED_AT = "UPDATE app.connection_profile SET semantic_synced_at = now() WHERE connection_profile_id = %s"

SELECT_SEMANTIC_COUNTS = """
    SELECT
        (SELECT count(*) FROM app.table_card WHERE connection_profile_id = %s AND source = 'generated') AS generated_table_cards,
        (
            SELECT count(*)
            FROM app.sensitive_column AS sc
            JOIN app.table_card AS tc USING (table_card_id)
            WHERE tc.connection_profile_id = %s AND sc.source = 'detected'
        ) AS detected_sensitive_columns
"""

@dataclass(frozen=True)
class SyncState:
    semantic_synced_at: datetime | None

@dataclass(frozen=True)
class ExistingCard:
    table_card_id: int
    schema_name: str
    table_name: str
    source: str

@dataclass(frozen=True)
class ExistingSensitiveColumn:
    sensitive_column_id: int
    schema_name: str
    table_name: str
    column_name: str
    source: str

@dataclass(frozen=True)
class SemanticCounts:
    generated_table_cards: int
    detected_sensitive_columns: int

@dataclass(frozen=True)
class SemanticRepository:
    connection: Connection

    def get_sync_state(self, connection_id: int) -> SyncState | None:
        with self.connection.cursor(row_factory=class_row(SyncState)) as cursor:
            return cursor.execute(SELECT_SYNC_STATE, (connection_id,)).fetchone()

    def lock_connection(self, connection_id: int) -> None:
        self.connection.execute(LOCK_CONNECTION_PROFILE, (connection_id,))

    def list_table_cards(self, connection_id: int) -> list[ExistingCard]:
        with self.connection.cursor(row_factory=class_row(ExistingCard)) as cursor:
            return cursor.execute(SELECT_TABLE_CARDS, (connection_id,)).fetchall()

    def list_sensitive_columns(self, connection_id: int) -> list[ExistingSensitiveColumn]:
        with self.connection.cursor(row_factory=class_row(ExistingSensitiveColumn)) as cursor:
            return cursor.execute(SELECT_SENSITIVE_COLUMNS, (connection_id,)).fetchall()

    def list_example_questions(self, connection_id: int, limit: int) -> list[str]:
        return [question for (question,) in self.connection.execute(SELECT_EXAMPLE_QUESTIONS, (connection_id, limit))]

    def upsert_generated_cards(self, connection_id: int, cards: list[GeneratedCard]) -> None:
        rows = [(connection_id, card.schema_name, card.table_name, card.summary, card.grain, card.estimated_row_count) for card in cards]
        with self.connection.cursor() as cursor:
            cursor.executemany(UPSERT_GENERATED_CARD, rows)

    def delete_generated_cards(self, table_card_ids: list[int]) -> None:
        self.connection.execute(DELETE_GENERATED_CARDS, (table_card_ids,))

    def insert_detected_columns(self, connection_id: int, columns: list[ColumnReference]) -> None:
        rows = [(column, connection_id, schema, table) for schema, table, column in columns]
        with self.connection.cursor() as cursor:
            cursor.executemany(INSERT_DETECTED_COLUMN, rows)

    def delete_detected_columns(self, sensitive_column_ids: list[int]) -> None:
        self.connection.execute(DELETE_DETECTED_COLUMNS, (sensitive_column_ids,))

    def mark_synced(self, connection_id: int) -> None:
        self.connection.execute(UPDATE_SYNCED_AT, (connection_id,))

    def count(self, connection_id: int) -> SemanticCounts:
        with self.connection.cursor(row_factory=class_row(SemanticCounts)) as cursor:
            return cursor.execute(SELECT_SEMANTIC_COUNTS, (connection_id, connection_id)).fetchone()
