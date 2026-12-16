from pathlib import Path
import psycopg
import pytest
from fastapi.testclient import TestClient
from app.settings import settings
from evaluation import run_evaluation
from evaluation.run_evaluation import EvaluationSettings, temporary_retail_connection

RETAIL_TABLE_COUNT = 13
COUNT_SEMANTIC_LAYER = """
SELECT
    (SELECT count(*) FROM app.table_card WHERE connection_profile_id = %(id)s AND source = 'manual'),
    (SELECT count(*) FROM app.glossary_term WHERE connection_profile_id = %(id)s),
    (SELECT count(*) FROM app.example_query WHERE connection_profile_id = %(id)s)
"""
BROKEN_SEMANTIC_LAYER = "INSERT INTO app.no_such_table VALUES (1);"

class SetupFailed(Exception):
    pass

def connection_ids(client: TestClient) -> list[int]:
    response = client.get("/connections")
    response.raise_for_status()
    return [item["connection_id"] for item in response.json()]

def semantic_counts(connection_id: int) -> tuple[int, int, int]:
    with psycopg.connect(
        host=settings.app_db_host,
        port=settings.app_db_port,
        dbname=settings.app_db_name,
        user=settings.app_db_user,
        password=settings.app_db_password.get_secret_value()
    ) as connection:
        row = connection.execute(COUNT_SEMANTIC_LAYER, {"id": connection_id}).fetchone()
    assert row is not None
    return row

def test_temporary_connection_loads_the_semantic_layer_and_is_deleted(client: TestClient) -> None:
    with temporary_retail_connection(client, EvaluationSettings()) as connection_id:
        assert connection_id in connection_ids(client)
        table_cards, glossary_terms, example_queries = semantic_counts(connection_id)
        assert table_cards == RETAIL_TABLE_COUNT
        assert glossary_terms > 0 and example_queries > 0
    assert connection_id not in connection_ids(client)
    assert semantic_counts(connection_id) == (0, 0, 0)

def test_temporary_connection_is_deleted_after_an_error(client: TestClient) -> None:
    with pytest.raises(SetupFailed), temporary_retail_connection(client, EvaluationSettings()) as connection_id:
        raise SetupFailed
    assert connection_id not in connection_ids(client)
    assert semantic_counts(connection_id) == (0, 0, 0)

def test_temporary_connection_is_deleted_when_the_semantic_layer_fails(client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    broken = tmp_path / "broken.sql"
    broken.write_text(BROKEN_SEMANTIC_LAYER, encoding="utf-8")
    monkeypatch.setattr(run_evaluation, "SEMANTIC_LAYER_PATH", broken)
    before = connection_ids(client)
    with pytest.raises(psycopg.errors.UndefinedTable), temporary_retail_connection(client, EvaluationSettings()):
        pass
    assert connection_ids(client) == before
