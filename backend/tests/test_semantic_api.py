import sqlite3
from collections.abc import Callable
from pathlib import Path
import psycopg
from fastapi.testclient import TestClient
from app.agent.tools import explain, schema_context
from tests.conftest import open_target, sync_counts

MISSING_ID = 2147483647
CLOSED_PORT = 1
RETAIL_TABLE_COUNT = 13
MANUAL_REGION_SUMMARY = "Sales regions, maintained by hand."

SELECT_CARDS = """
    SELECT table_name, source, summary, grain
    FROM app.table_card
    WHERE connection_profile_id = %s
    ORDER BY table_name
"""

SELECT_SENSITIVE_COLUMNS = """
    SELECT tc.table_name, sc.column_name, sc.sensitivity, sc.reason, sc.source
    FROM app.sensitive_column AS sc
    JOIN app.table_card AS tc USING (table_card_id)
    WHERE tc.connection_profile_id = %s
    ORDER BY tc.table_name, sc.column_name
"""

SELECT_SYNCED_AT = "SELECT semantic_synced_at FROM app.connection_profile WHERE connection_profile_id = %s"

INSERT_MANUAL_REGION_CARD = """
    INSERT INTO app.table_card (connection_profile_id, schema_name, table_name, summary, grain)
    VALUES (%s, 'retail', 'region', %s, 'One row per region.')
"""

INSERT_EXAMPLE = "INSERT INTO app.example_query (connection_profile_id, question, sql_text) VALUES (%s, %s, 'SELECT 1')"

EXAMPLE_QUESTIONS = ["How many stores are there?", "Which city has the most customers?", "What is the revenue by month?", "Which brand sells most?"]

Index = Callable[[int], dict]

def card_names(app_db: psycopg.Connection, connection_id: int) -> list[str]:
    return [name for name, _, _, _ in app_db.execute(SELECT_CARDS, (connection_id,))]

def test_index_generates_cards_and_detects_sensitive_columns(index: Index, retail_connection: dict, app_db: psycopg.Connection) -> None:
    connection_id = retail_connection["connection_id"]
    assert sync_counts(index(connection_id)) == (RETAIL_TABLE_COUNT, 2)
    cards = {name: (source, summary, grain) for name, source, summary, grain in app_db.execute(SELECT_CARDS, (connection_id,))}
    assert len(cards) == RETAIL_TABLE_COUNT
    assert {source for source, _, _ in cards.values()} == {"generated"}
    assert cards["customer"][1].startswith(
        "Table retail.customer. Columns: customer_id (integer, primary key), city_id (integer, references retail.city)"
    )
    assert "email (text, sensitive)" in cards["customer"][1]
    assert "segment (text; values: Bireysel, Kurumsal, Premium)" in cards["customer"][1]
    assert cards["receipt_line"][2] == "One row per receipt_id and line_number."
    assert app_db.execute(SELECT_SENSITIVE_COLUMNS, (connection_id,)).fetchall() == [
        ("customer", "email", "personal_data", "Detected by column name.", "detected"),
        ("customer", "phone", "personal_data", "Detected by column name.", "detected")
    ]
    assert app_db.execute(SELECT_SYNCED_AT, (connection_id,)).fetchone()[0] is not None

def test_detected_columns_protect_agent_queries(client: TestClient, index: Index, retail_connection: dict) -> None:
    connection_id = retail_connection["connection_id"]
    index(connection_id)
    target = open_target(connection_id)
    outcome = explain(target, "SELECT email FROM retail.customer")
    assert outcome.status is not None
    last = outcome.validations[-1]
    assert (last.rule_code, last.passed, last.message) == ("sensitive_columns", False, "Column retail.customer.email is flagged as sensitive")
    columns = {column.name: column for column in schema_context(target, ["retail.customer"])[0].columns}
    assert (columns["email"].is_sensitive, columns["email"].values) == (True, None)
    assert columns["phone"].is_sensitive is True

def test_second_index_is_idempotent(index: Index, retail_connection: dict, app_db: psycopg.Connection) -> None:
    connection_id = retail_connection["connection_id"]
    first = index(connection_id)
    cards = app_db.execute(SELECT_CARDS, (connection_id,)).fetchall()
    sensitive = app_db.execute(SELECT_SENSITIVE_COLUMNS, (connection_id,)).fetchall()
    assert index(connection_id) == first
    assert app_db.execute(SELECT_CARDS, (connection_id,)).fetchall() == cards
    assert app_db.execute(SELECT_SENSITIVE_COLUMNS, (connection_id,)).fetchall() == sensitive

def test_manual_card_is_never_replaced(index: Index, retail_connection: dict, app_db: psycopg.Connection) -> None:
    connection_id = retail_connection["connection_id"]
    app_db.execute(INSERT_MANUAL_REGION_CARD, (connection_id, MANUAL_REGION_SUMMARY))
    assert index(connection_id)["generated_table_cards"] == RETAIL_TABLE_COUNT - 1
    cards = {name: (source, summary, grain) for name, source, summary, grain in app_db.execute(SELECT_CARDS, (connection_id,))}
    assert cards["region"] == ("manual", MANUAL_REGION_SUMMARY, "One row per region.")

def test_manual_sensitive_column_is_kept(index: Index, sensitive_email: dict, app_db: psycopg.Connection) -> None:
    connection_id = sensitive_email["connection_id"]
    assert sync_counts(index(connection_id)) == (RETAIL_TABLE_COUNT - 1, 1)
    assert app_db.execute(SELECT_SENSITIVE_COLUMNS, (connection_id,)).fetchall() == [
        ("customer", "email", "personal_data", "Customer e-mail address.", "manual"),
        ("customer", "phone", "personal_data", "Detected by column name.", "detected")
    ]

def test_index_removes_cards_of_dropped_tables(
    client: TestClient,
    index: Index,
    create_connection: Callable[..., dict],
    app_db: psycopg.Connection,
    tmp_path: Path
) -> None:
    path = tmp_path / "members.db"
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE member (member_id INTEGER PRIMARY KEY, nickname TEXT, Email TEXT)")
        connection.execute("CREATE TABLE archive (archive_id INTEGER PRIMARY KEY)")
        members = [("ada", "ada@example.test"), ("bob", "bob@example.test")]
        connection.executemany("INSERT INTO member (nickname, Email) VALUES (?, ?)", members)
    connection_id = create_connection(database_type="sqlite", host=None, port=None, database_name=str(path))["connection_id"]
    assert sync_counts(index(connection_id)) == (2, 1)
    assert card_names(app_db, connection_id) == ["archive", "member"]
    with sqlite3.connect(path) as connection:
        connection.execute("DROP TABLE archive")
    assert sync_counts(index(connection_id)) == (1, 1)
    assert card_names(app_db, connection_id) == ["member"]
    assert explain(open_target(connection_id), "SELECT EMAIL FROM MEMBER").status is not None

def test_index_reports_target_and_missing_connection_errors(client: TestClient, create_connection: Callable[..., dict]) -> None:
    created = create_connection(host="127.0.0.1", port=CLOSED_PORT, database_name="retail", username="analyst")
    assert client.post(f"/connections/{created['connection_id']}/index").status_code == 502
    assert client.post(f"/connections/{MISSING_ID}/index").status_code == 404

def test_semantic_overview_starts_empty(client: TestClient, retail_connection: dict) -> None:
    response = client.get(f"/connections/{retail_connection['connection_id']}/semantic")
    assert response.status_code == 200
    assert response.json() == {"sensitive_columns": [], "example_questions": []}

def test_semantic_overview_lists_protected_columns_and_first_examples(
    client: TestClient,
    index: Index,
    retail_connection: dict,
    app_db: psycopg.Connection
) -> None:
    connection_id = retail_connection["connection_id"]
    index(connection_id)
    for question in EXAMPLE_QUESTIONS:
        app_db.execute(INSERT_EXAMPLE, (connection_id, question))
    overview = client.get(f"/connections/{connection_id}/semantic").json()
    columns = sorted((column["schema_name"], column["table_name"], column["column_name"]) for column in overview["sensitive_columns"])
    assert columns == [("retail", "customer", "email"), ("retail", "customer", "phone")]
    assert overview["example_questions"] == EXAMPLE_QUESTIONS[:3]

def test_semantic_overview_of_missing_connection_returns_404(client: TestClient) -> None:
    assert client.get(f"/connections/{MISSING_ID}/semantic").status_code == 404
