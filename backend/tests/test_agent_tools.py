import sqlite3
from collections.abc import Callable
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from app.agent.errors import AgentError
from app.agent.tools import ContextColumn, ContextTable, explain, schema_context
from app.connections.repository import ConnectionNotFoundError
from tests.conftest import open_target

MISSING_ID = 2147483647
RETAIL_TABLE_COUNT = 13
AGENT_RULES = ["single_statement", "read_only", "known_objects", "sensitive_columns", "explain_cost"]
LIBRARY_SCHEMA = """
    CREATE TABLE author (id INTEGER PRIMARY KEY, name TEXT NOT NULL);
    CREATE TABLE book (id INTEGER PRIMARY KEY, author_id INTEGER NOT NULL REFERENCES author (id), title TEXT NOT NULL);
    INSERT INTO author (id, name) VALUES (1, 'Sait Faik'), (2, 'Orhan Veli');
    INSERT INTO book (id, author_id, title) VALUES (1, 1, 'Semaver'), (2, 2, 'Garip');
"""

def columns_by_name(table: ContextTable) -> dict[str, ContextColumn]:
    return {column.name: column for column in table.columns}

def history_total(client: TestClient, connection_id: int) -> int:
    return client.get("/history", params={"connection_id": connection_id}).json()["total"]

def test_target_reads_the_catalog_once_with_foreign_keys(client: TestClient, retail_connection: dict) -> None:
    target = open_target(retail_connection["connection_id"])
    tables = {table.table_name: table for table in target.catalog.tables if table.schema_name == "retail"}
    assert target.dialect == "postgres"
    assert len(tables) == RETAIL_TABLE_COUNT
    assert {key.referenced_table for key in tables["receipt_line"].foreign_keys} == {"receipt", "product"}

def test_schema_context_for_retail(client: TestClient, sensitive_email: dict) -> None:
    target = open_target(sensitive_email["connection_id"])
    category, customer = schema_context(target, ["retail.category", "retail.customer"])
    assert (category.table_name, customer.table_name) == ("category", "customer")
    category_columns = columns_by_name(category)
    assert "Klima" in (category_columns["name"].values or [])
    assert (category_columns["category_id"].is_primary_key, category_columns["category_id"].values) == (True, None)
    customer_columns = columns_by_name(customer)
    assert (customer_columns["email"].is_sensitive, customer_columns["email"].values) == (True, None)
    assert customer_columns["phone"].is_sensitive is False
    assert customer_columns["full_name"].values is None
    assert customer_columns["segment"].values == ["Bireysel", "Kurumsal", "Premium"]
    assert [(key.columns, key.referenced_table) for key in customer.foreign_keys] == [(["city_id"], "city")]

def test_schema_context_rejects_unknown_tables(client: TestClient, retail_connection: dict) -> None:
    target = open_target(retail_connection["connection_id"])
    with pytest.raises(AgentError) as error:
        schema_context(target, ["retail.region", "retail.ghost", "public.region"])
    assert error.value.message == "Unknown tables: retail.ghost, public.region"

def test_schema_context_for_sqlite(client: TestClient, create_connection: Callable[..., dict], tmp_path: Path) -> None:
    path = tmp_path / "library.db"
    with sqlite3.connect(path) as connection:
        connection.executescript(LIBRARY_SCHEMA)
    connection.close()
    created = create_connection(database_type="sqlite", host=None, port=None, database_name=str(path))
    target = open_target(created["connection_id"])
    assert target.dialect == "sqlite"
    book, author = schema_context(target, ["main.book", "main.author"])
    assert columns_by_name(author)["name"].values == ["Orhan Veli", "Sait Faik"]
    assert columns_by_name(book)["title"].values == ["Garip", "Semaver"]
    assert [(key.columns, key.referenced_table) for key in book.foreign_keys] == [(["author_id"], "author")]

def test_explain_returns_plan_without_history(client: TestClient, retail_connection: dict) -> None:
    connection_id = retail_connection["connection_id"]
    before = history_total(client, connection_id)
    outcome = explain(open_target(connection_id), "SELECT name FROM retail.category")
    assert (outcome.status, outcome.error_message) == (None, None)
    assert "cost=" in (outcome.plan or "")
    assert [result.rule_code for result in outcome.validations] == AGENT_RULES
    assert history_total(client, connection_id) == before

def test_explain_rejects_sensitive_columns_for_agent(client: TestClient, sensitive_email: dict) -> None:
    outcome = explain(open_target(sensitive_email["connection_id"]), "SELECT email FROM retail.customer")
    assert outcome.status is not None
    assert outcome.validations[-1].rule_code == "sensitive_columns"

@pytest.mark.parametrize(
    ("sql", "rule_code"),
    [
        ("DELETE FROM retail.receipt;", "read_only"),
        ("SELECT r.total FROM retail.receipt AS r;", "known_objects")
    ]
)
def test_explain_rejects_unsafe_or_invalid_sql(client: TestClient, retail_connection: dict, sql: str, rule_code: str) -> None:
    outcome = explain(open_target(retail_connection["connection_id"]), sql)
    assert outcome.status is not None
    assert rule_code in [result.rule_code for result in outcome.validations if not result.passed]

def test_explain_suggests_the_qualified_table(client: TestClient, retail_connection: dict) -> None:
    outcome = explain(open_target(retail_connection["connection_id"]), "SELECT name FROM region")
    assert (outcome.status is not None, outcome.plan) == (True, None)
    assert "did you mean retail.region?" in (outcome.error_message or "")

def test_missing_connection_is_reported(client: TestClient) -> None:
    with pytest.raises(ConnectionNotFoundError):
        open_target(MISSING_ID)
