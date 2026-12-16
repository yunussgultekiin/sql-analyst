import os
from dataclasses import replace
import pytest
from app.adapters.postgres import PostgresAdapter
from app.adapters.protocol import ConnectionTarget, TargetDatabaseError, TargetTimeoutError
from app.catalog.er_diagram import build_er_diagram
from app.agent.tools import sample_values
from tests.conftest import RETAIL_HOST, RETAIL_PORT

RETAIL_DATABASE = "retail"
ANALYST_USER = "analyst"
AGENT_USER = "nl2sql_agent"
RETAIL_TABLE_COUNT = 13

def retail_target(password: str, username: str = ANALYST_USER) -> ConnectionTarget:
    return ConnectionTarget(
        database_type="postgresql",
        host=RETAIL_HOST,
        port=RETAIL_PORT,
        database_name=RETAIL_DATABASE,
        username=username,
        password=password
    )

@pytest.fixture(scope="module")
def adapter() -> PostgresAdapter:
    return PostgresAdapter(retail_target(os.environ["RETAIL_DB_ANALYST_PASSWORD"]))

@pytest.fixture(scope="module")
def agent_adapter() -> PostgresAdapter:
    return PostgresAdapter(retail_target(os.environ["RETAIL_DB_NL2SQL_AGENT_PASSWORD"], AGENT_USER))

def test_returns_server_version(adapter: PostgresAdapter) -> None:
    assert adapter.test().startswith("16.")

def test_catalog_contains_only_retail_tables(adapter: PostgresAdapter) -> None:
    catalog = adapter.read_catalog()
    assert "retail" not in catalog.search_path
    tables = catalog.tables
    assert len(tables) == RETAIL_TABLE_COUNT
    assert {table.schema_name for table in tables} == {"retail"}
    names = [table.table_name for table in tables]
    assert names == sorted(names)
    receipt_line = next(table for table in tables if table.table_name == "receipt_line")
    assert receipt_line.primary_key == ["receipt_id", "line_number"]
    assert receipt_line.unique_constraints == [["receipt_id", "product_id"]]
    assert [column.ordinal for column in receipt_line.columns] == sorted(column.ordinal for column in receipt_line.columns)
    assert receipt_line.estimated_row_count > 0

def test_catalog_includes_partially_readable_tables(agent_adapter: PostgresAdapter) -> None:
    tables = {table.table_name: table for table in agent_adapter.read_catalog().tables}
    assert len(tables) == RETAIL_TABLE_COUNT
    assert {"segment", "email", "phone"} <= {column.name for column in tables["customer"].columns}

def test_sampling_skips_unreadable_columns(agent_adapter: PostgresAdapter) -> None:
    customer = next(table for table in agent_adapter.read_catalog().tables if table.table_name == "customer")
    columns = {column.name: column for column in customer.columns}
    assert sample_values(agent_adapter, customer, columns["email"], "postgres") is None
    assert sample_values(agent_adapter, customer, columns["segment"], "postgres") == ["Bireysel", "Kurumsal", "Premium"]

def test_er_diagram_labels(adapter: PostgresAdapter) -> None:
    labels = {(edge.target_table, edge.source_table): edge.label for edge in build_er_diagram(adapter.read_catalog()).edges}
    assert labels[("retail.region", "retail.city")] == "1:N"
    assert labels[("retail.receipt_line", "retail.product_return")] == "1:0..1"
    assert labels[("retail.customer", "retail.receipt")] == "0..1:N"

def test_connection_is_read_only(adapter: PostgresAdapter) -> None:
    with pytest.raises(TargetDatabaseError, match="read-only"), adapter.connect() as connection:
        connection.execute("CREATE TABLE retail.intruder (id integer)")

def test_wrong_password_raises_target_error() -> None:
    with pytest.raises(TargetDatabaseError, match="password authentication failed"):
        PostgresAdapter(retail_target("not-the-password")).test()

@pytest.mark.parametrize(("changes", "code"), [
    ({"password": "not-the-password"}, "authentication_failed"),
    ({"password": None}, "password_required"),
    ({"database_name": "missing"}, "database_not_found"),
    ({"host": "missing.invalid"}, "host_not_found"),
    ({"port": 1}, "connection_failed")
])
def test_connection_error_codes(adapter: PostgresAdapter, changes: dict, code: str) -> None:
    with pytest.raises(TargetDatabaseError) as raised:
        PostgresAdapter(replace(adapter.target, **changes)).test()
    assert raised.value.code == code

@pytest.mark.parametrize(("sql", "code"), [
    ("SELECT missing FROM retail.region", "unknown_object"),
    ("SELEC 1", "syntax_error"),
    ("SELECT 1 / 0", "database_error")
])
def test_query_error_codes(adapter: PostgresAdapter, sql: str, code: str) -> None:
    with pytest.raises(TargetDatabaseError) as raised:
        adapter.execute(sql, 1)
    assert raised.value.code == code

def test_unreadable_column_is_permission_denied(agent_adapter: PostgresAdapter) -> None:
    with pytest.raises(TargetDatabaseError) as raised:
        agent_adapter.execute("SELECT email FROM retail.customer", 1)
    assert raised.value.code == "permission_denied"

def test_execute_returns_columns_and_types(adapter: PostgresAdapter) -> None:
    result = adapter.execute("SELECT region_id, name FROM retail.region ORDER BY region_id", 100)
    assert [(column.name, column.data_type) for column in result.columns] == [("region_id", "int4"), ("name", "text")]
    assert len(result.rows) == 4
    assert result.rows[0][0] == 1
    assert result.truncated is False

def test_execute_truncates_to_max_rows(adapter: PostgresAdapter) -> None:
    result = adapter.execute("SELECT city_id FROM retail.city ORDER BY city_id", 3)
    assert result.rows == [(1,), (2,), (3,)]
    assert result.truncated is True

def test_explain_returns_plan_text(adapter: PostgresAdapter) -> None:
    plan = adapter.explain("SELECT count(*) FROM retail.receipt")
    assert "cost=" in plan

def test_statement_timeout_raises_timeout_error(adapter: PostgresAdapter) -> None:
    with pytest.raises(TargetTimeoutError) as raised, adapter.connect() as connection:
        connection.execute("SET statement_timeout = 100")
        connection.execute("SELECT pg_sleep(1)")
    assert raised.value.code == "query_timeout"
