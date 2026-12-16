import os
import sqlite3
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from app.adapters.postgres import PostgresAdapter
from app.adapters.protocol import ConnectionTarget, QueryResult
from app.adapters.sqlite import SqliteAdapter
from app.analysis.analyzer import analyze_result
from app.settings import settings
from tests.conftest import RETAIL_HOST, RETAIL_PORT
from tests.test_analysis_api import MONTHLY_REVENUE, PAYMENT_TOTALS, REGION_REVENUE

AGENT_QUESTION = "How is revenue distributed?"
SAMPLE_COLUMNS = "region_id, month, region, revenue, orders, comment"
SAMPLE_ROWS = [
    (1, "2024-01-01", "north", "1200.50", 10),
    (2, "2024-02-01", "south", "980.25", 7),
    (3, "2024-03-01", "east", "1430.00", 12),
    (4, "2024-04-01", "west", "760.75", 5)
]
POSTGRES_SAMPLE = "SELECT {columns} FROM (VALUES {rows}) AS sample ({columns}) ORDER BY region_id"
POSTGRES_SAMPLE_ROW = "({region_id}, DATE '{month}', '{region}', {revenue}::numeric, {orders}, NULL::text)"
SQLITE_SCHEMA = "CREATE TABLE sample (region_id INTEGER, month TEXT, region TEXT, revenue REAL, orders INTEGER, comment TEXT)"
SQLITE_INSERT = "INSERT INTO sample VALUES (?, ?, ?, ?, ?, NULL)"
SQLITE_SAMPLE = f"SELECT {SAMPLE_COLUMNS} FROM sample ORDER BY region_id"
EXPECTED_ROLES = ["id", "time", "label", "measure", "measure", "unknown"]

def run(client: TestClient, connection_id: int, sql: str, **extra: str) -> dict:
    response = client.post("/queries/run", json={"connection_id": connection_id, "sql": sql} | extra)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "succeeded", body["error_message"]
    return body["analysis"]

@pytest.mark.parametrize("sql", [MONTHLY_REVENUE, REGION_REVENUE, PAYMENT_TOTALS])
def test_manual_and_agent_analysis_are_identical(client: TestClient, retail_connection: dict, sql: str) -> None:
    manual = run(client, retail_connection["connection_id"], sql)
    agent = run(client, retail_connection["connection_id"], sql, source="agent", question=AGENT_QUESTION)
    assert manual == agent
    if manual["chart"] is not None:
        assert manual["chart"]["content"] == agent["chart"]["content"]

def postgres_sample() -> QueryResult:
    target = ConnectionTarget(
        database_type="postgresql",
        host=RETAIL_HOST,
        port=RETAIL_PORT,
        database_name="retail",
        username="analyst",
        password=os.environ["RETAIL_DB_ANALYST_PASSWORD"]
    )
    rows = ", ".join(
        POSTGRES_SAMPLE_ROW.format(region_id=region_id, month=month, region=region, revenue=revenue, orders=orders)
        for region_id, month, region, revenue, orders in SAMPLE_ROWS
    )
    return PostgresAdapter(target).execute(POSTGRES_SAMPLE.format(columns=SAMPLE_COLUMNS, rows=rows), settings.max_rows)

def sqlite_sample(path: Path) -> QueryResult:
    with sqlite3.connect(path) as connection:
        connection.execute(SQLITE_SCHEMA)
        connection.executemany(SQLITE_INSERT, [(*row[:3], float(row[3]), row[4]) for row in SAMPLE_ROWS])
    connection.close()
    target = ConnectionTarget(database_type="sqlite", host=None, port=None, database_name=str(path), username=None, password=None)
    return SqliteAdapter(target).execute(SQLITE_SAMPLE, settings.max_rows)

def test_postgres_and_sqlite_produce_same_roles(tmp_path: Path) -> None:
    postgres = analyze_result(postgres_sample())
    sqlite = analyze_result(sqlite_sample(tmp_path / "sample.db"))
    assert [column.role for column in postgres.columns] == EXPECTED_ROLES
    assert [column.role for column in sqlite.columns] == EXPECTED_ROLES
    assert postgres.findings == sqlite.findings
    assert postgres.kpis == sqlite.kpis
