from collections.abc import Callable
from datetime import datetime
import psycopg
import pytest
from fastapi.testclient import TestClient
from tests.conftest import MOCK_MODEL, MOCK_PROVIDER, FakeEmbedder

MISSING_ID = 2147483647
GLOSSARY_TERM_COUNT = 70
QUESTION = "How many regions are there?"
REGION_COUNT_SQL = "SELECT count(*) AS regions FROM retail.region"
RETAIL_TABLE_COUNT = 13
RETAIL_DETECTED_COLUMNS = 2
CLOSED_PORT = 1

INSERT_SEMANTIC_LAYER = """
    WITH cards AS (
        INSERT INTO app.table_card (connection_profile_id, schema_name, table_name, summary, grain)
        VALUES (%(connection_id)s, 'retail', 'region', 'Regions.', 'One row per region.'),
               (%(connection_id)s, 'retail', 'city', 'Cities.', 'One row per city.')
    ),
    terms AS (
        INSERT INTO app.glossary_term (connection_profile_id, term, definition)
        SELECT %(connection_id)s, 'term ' || number, 'Definition ' || number
        FROM generate_series(1, %(term_count)s) AS number
    )
    INSERT INTO app.example_query (connection_profile_id, question, sql_text)
    VALUES (%(connection_id)s, 'How many cities are there?', 'SELECT count(*) FROM retail.city')
"""

COUNT_EMBEDDINGS = """
    SELECT count(*)
    FROM (
        SELECT e.embedding_model_id FROM app.table_card_embedding AS e JOIN app.table_card AS s USING (table_card_id)
        WHERE s.connection_profile_id = %(connection_id)s
        UNION ALL
        SELECT e.embedding_model_id FROM app.glossary_term_embedding AS e JOIN app.glossary_term AS s USING (glossary_term_id)
        WHERE s.connection_profile_id = %(connection_id)s
        UNION ALL
        SELECT e.embedding_model_id FROM app.example_query_embedding AS e JOIN app.example_query AS s USING (example_query_id)
        WHERE s.connection_profile_id = %(connection_id)s
    ) AS embedding
"""

COUNT_EXAMPLE_EMBEDDINGS = """
    SELECT count(e.example_query_id)
    FROM app.example_query AS q
    LEFT JOIN app.example_query_embedding AS e USING (example_query_id)
    WHERE q.example_query_id = %s
"""

COUNT_SEMANTIC_ROWS = """
    SELECT
        (SELECT count(*) FROM app.table_card WHERE connection_profile_id = %(connection_id)s AND source = 'generated'),
        (
            SELECT count(*) FROM app.sensitive_column AS sc JOIN app.table_card AS tc USING (table_card_id)
            WHERE tc.connection_profile_id = %(connection_id)s AND sc.source = 'detected'
        )
"""

def semantic_rows(app_db: psycopg.Connection, connection_id: int) -> tuple[int, int]:
    return app_db.execute(COUNT_SEMANTIC_ROWS, {"connection_id": connection_id}).fetchone()

def embedding_count(app_db: psycopg.Connection, connection_id: int) -> int:
    return app_db.execute(COUNT_EMBEDDINGS, {"connection_id": connection_id}).fetchone()[0]

@pytest.fixture
def semantic_connection(retail_connection: dict, app_db: psycopg.Connection, mock_embedding_cleanup: None) -> dict:
    app_db.execute(INSERT_SEMANTIC_LAYER, {"connection_id": retail_connection["connection_id"], "term_count": GLOSSARY_TERM_COUNT})
    return retail_connection

def test_index_embeds_semantic_layer(
    client: TestClient,
    mock_embedder: Callable[[FakeEmbedder], FakeEmbedder],
    semantic_connection: dict,
    app_db: psycopg.Connection
) -> None:
    connection_id = semantic_connection["connection_id"]
    assert embedding_count(app_db, connection_id) == 0
    assert client.get(f"/connections/{connection_id}").json()["ai_prepared_at"] is None
    embedder = mock_embedder(FakeEmbedder())
    response = client.post(f"/connections/{connection_id}/index")
    assert response.status_code == 200, response.text
    assert response.json() == {
        "provider": MOCK_PROVIDER,
        "model": MOCK_MODEL,
        "table_cards": RETAIL_TABLE_COUNT,
        "generated_table_cards": RETAIL_TABLE_COUNT - 2,
        "glossary_terms": GLOSSARY_TERM_COUNT,
        "example_queries": 1,
        "detected_sensitive_columns": RETAIL_DETECTED_COLUMNS
    }
    assert embedder.batches == [64, 20]
    prepared = client.get(f"/connections/{connection_id}").json()
    assert datetime.fromisoformat(prepared["ai_prepared_at"]) > datetime.fromisoformat(prepared["updated_at"])
    assert embedding_count(app_db, connection_id) == 84
    assert client.post(f"/connections/{connection_id}/index").status_code == 200
    assert embedding_count(app_db, connection_id) == 84

def test_index_reports_an_unavailable_embedder(
    client: TestClient,
    mock_embedder: Callable[[FakeEmbedder], FakeEmbedder],
    semantic_connection: dict,
    app_db: psycopg.Connection
) -> None:
    mock_embedder(FakeEmbedder(available=False))
    connection_id = semantic_connection["connection_id"]
    response = client.post(f"/connections/{connection_id}/index")
    assert (response.status_code, response.json()["detail"]) == (503, "Embedding model is not available.")
    assert embedding_count(app_db, connection_id) == 0

def test_index_embeds_generated_cards(
    client: TestClient,
    mock_embedder: Callable[[FakeEmbedder], FakeEmbedder],
    retail_connection: dict,
    app_db: psycopg.Connection,
    mock_embedding_cleanup: None
) -> None:
    embedder = mock_embedder(FakeEmbedder())
    connection_id = retail_connection["connection_id"]
    response = client.post(f"/connections/{connection_id}/index")
    assert response.status_code == 200, response.text
    assert response.json() == {
        "provider": MOCK_PROVIDER,
        "model": MOCK_MODEL,
        "table_cards": RETAIL_TABLE_COUNT,
        "generated_table_cards": RETAIL_TABLE_COUNT,
        "glossary_terms": 0,
        "example_queries": 0,
        "detected_sensitive_columns": RETAIL_DETECTED_COLUMNS
    }
    assert embedder.batches == [RETAIL_TABLE_COUNT]
    assert embedding_count(app_db, connection_id) == RETAIL_TABLE_COUNT

def test_index_keeps_semantic_sync_when_the_embedder_is_unavailable(
    client: TestClient,
    mock_embedder: Callable[[FakeEmbedder], FakeEmbedder],
    retail_connection: dict,
    app_db: psycopg.Connection
) -> None:
    mock_embedder(FakeEmbedder(available=False))
    connection_id = retail_connection["connection_id"]
    assert client.post(f"/connections/{connection_id}/index").status_code == 503
    assert semantic_rows(app_db, connection_id) == (RETAIL_TABLE_COUNT, RETAIL_DETECTED_COLUMNS)
    assert embedding_count(app_db, connection_id) == 0

def test_index_unreachable_target_returns_502(
    client: TestClient,
    mock_embedder: Callable[[FakeEmbedder], FakeEmbedder],
    create_connection: Callable[..., dict]
) -> None:
    mock_embedder(FakeEmbedder(available=False))
    created = create_connection(host="127.0.0.1", port=CLOSED_PORT, database_name="retail", username="analyst")
    response = client.post(f"/connections/{created['connection_id']}/index")
    assert response.status_code == 502
    assert response.json()["detail"]

def test_index_missing_connection_returns_404(client: TestClient, mock_embedder: Callable[[FakeEmbedder], FakeEmbedder]) -> None:
    mock_embedder(FakeEmbedder(available=False))
    assert client.post(f"/connections/{MISSING_ID}/index").status_code == 404

def run_agent_query(client: TestClient, connection_id: int, sql: str = REGION_COUNT_SQL) -> dict:
    response = client.post("/queries/run", json={"connection_id": connection_id, "sql": sql, "source": "agent", "question": QUESTION})
    assert response.status_code == 200, response.text
    return response.json()

def test_save_example_indexes_succeeded_query(
    client: TestClient,
    mock_embedder: Callable[[FakeEmbedder], FakeEmbedder],
    retail_connection: dict,
    app_db: psycopg.Connection,
    mock_embedding_cleanup: None
) -> None:
    mock_embedder(FakeEmbedder())
    history_id = run_agent_query(client, retail_connection["connection_id"])["query_history_id"]
    response = client.post(f"/history/{history_id}/save-example", json={})
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["indexed"] is True
    assert app_db.execute(COUNT_EXAMPLE_EMBEDDINGS, (body["example_query_id"],)).fetchone()[0] == 1
    assert client.post(f"/history/{history_id}/save-example", json={}).status_code == 409

def test_save_example_keeps_row_when_the_embedder_is_unavailable(
    client: TestClient,
    mock_embedder: Callable[[FakeEmbedder], FakeEmbedder],
    retail_connection: dict,
    app_db: psycopg.Connection
) -> None:
    mock_embedder(FakeEmbedder(available=False))
    history_id = run_agent_query(client, retail_connection["connection_id"])["query_history_id"]
    response = client.post(f"/history/{history_id}/save-example", json={"question": "Count the regions"})
    assert response.status_code == 201
    body = response.json()
    assert body["indexed"] is False
    assert app_db.execute(COUNT_EXAMPLE_EMBEDDINGS, (body["example_query_id"],)).fetchone() == (0,)

def test_save_example_rejects_invalid_history(
    client: TestClient,
    mock_embedder: Callable[[FakeEmbedder], FakeEmbedder],
    retail_connection: dict
) -> None:
    mock_embedder(FakeEmbedder(available=False))
    connection_id = retail_connection["connection_id"]
    rejected_id = run_agent_query(client, connection_id, "DROP TABLE retail.region")["query_history_id"]
    assert client.post(f"/history/{rejected_id}/save-example", json={}).status_code == 422
    manual = client.post("/queries/run", json={"connection_id": connection_id, "sql": REGION_COUNT_SQL}).json()
    assert client.post(f"/history/{manual['query_history_id']}/save-example", json={}).status_code == 422
    assert client.post(f"/history/{MISSING_ID}/save-example", json={}).status_code == 404
