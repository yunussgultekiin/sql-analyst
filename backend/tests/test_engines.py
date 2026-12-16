from collections.abc import Callable
from dataclasses import dataclass, replace
from functools import cache
from types import ModuleType
import psycopg
import pymysql
import pytest
from fastapi.testclient import TestClient
from app.adapters import mysql as mysql_module
from app.adapters import sqlserver as sqlserver_module
from app.adapters.protocol import ConnectionTarget, DatabaseAdapter, TargetDatabaseError, TargetTimeoutError
from app.adapters.registry import ADAPTERS
from app.catalog.er_diagram import build_er_diagram
from app.catalog.schemas import CatalogForeignKey
from app.settings import settings
from tests.conftest import DATABASE_HOST, sync_counts

pytestmark = pytest.mark.engines

ENGINE_HOST = DATABASE_HOST
DATABASE_NAME = "smoke"
READER_USER = "smoke_reader"
READER_PASSWORD = "Smoke_Reader_Pass1"
ROOT_USER = "root"
ROOT_PASSWORD = "Smoke_Root_Pass1"
READ_ONLY_TRANSACTION_ERROR = "READ ONLY transaction"
ENGINE_DOWN = "{name} test engine is not running; start backend/tests/engines/docker-compose.yml"
SHORT_TIMEOUT_SECONDS = 1
SMALL_MAX_ROWS = 2
TABLE_NAMES = ["city", "customer", "customer_tag", "region", "tag"]
REGION_COUNT = 3
TABLE_ACCESS_DENIED = 1142
QUESTION = "Which customers are in each segment?"
INSERT_REGION = "INSERT INTO region (region_id, name) VALUES (99, 'Test')"
COUNT_REGIONS = "SELECT COUNT(*) FROM region"
GROUP_BY_SQL = """
    SELECT r.name AS region_name, COUNT(*) AS city_count
    FROM region AS r
    JOIN city AS c ON c.region_id = r.region_id
    GROUP BY r.name
    ORDER BY r.name
"""

SELECT_DETECTED_COLUMNS = """
    SELECT tc.table_name, sc.column_name
    FROM app.sensitive_column AS sc
    JOIN app.table_card AS tc USING (table_card_id)
    WHERE tc.connection_profile_id = %s AND sc.source = 'detected'
"""

SELECT_CUSTOMER_SUMMARY = "SELECT summary FROM app.table_card WHERE connection_profile_id = %s AND table_name = 'customer'"

@dataclass(frozen=True)
class Engine:
    database_type: str
    port: int
    schema_name: str
    version_marker: str
    sleep_sql: str
    write_error_marker: str
    module: ModuleType

ENGINES = {
    "mysql": Engine("mysql", 13306, "smoke", "8.4", "SELECT SLEEP(5) FROM region", "INSERT command denied", mysql_module),
    "mariadb": Engine("mariadb", 13307, "smoke", "MariaDB", "SELECT SLEEP(5)", "INSERT command denied", mysql_module),
    "sqlserver": Engine(
        "sqlserver",
        11433,
        "dbo",
        "SQL Server",
        "WAITFOR DELAY '00:00:05'; SELECT 1",
        "INSERT permission was denied",
        sqlserver_module
    )
}

def engine_target(engine: Engine, username: str = READER_USER, password: str = READER_PASSWORD) -> ConnectionTarget:
    return ConnectionTarget(
        database_type=engine.database_type,
        host=ENGINE_HOST,
        port=engine.port,
        database_name=DATABASE_NAME,
        username=username,
        password=password
    )

@cache
def engine_available(name: str) -> bool:
    try:
        ADAPTERS[name](engine_target(ENGINES[name])).test()
    except TargetDatabaseError:
        return False
    return True

@pytest.fixture(params=list(ENGINES))
def engine(request: pytest.FixtureRequest) -> Engine:
    if not engine_available(request.param):
        pytest.skip(ENGINE_DOWN.format(name=request.param))
    return ENGINES[request.param]

@pytest.fixture
def adapter(engine: Engine) -> DatabaseAdapter:
    return ADAPTERS[engine.database_type](engine_target(engine))

@pytest.fixture
def engine_connection(engine: Engine, create_connection: Callable[..., dict]) -> dict:
    return create_connection(
        database_type=engine.database_type,
        host=ENGINE_HOST,
        port=engine.port,
        database_name=DATABASE_NAME,
        username=READER_USER,
        password=READER_PASSWORD
    )

def run(client: TestClient, connection_id: int, sql: str, source: str = "manual") -> dict:
    payload = {"connection_id": connection_id, "sql": sql, "source": source, "question": QUESTION if source == "agent" else None}
    response = client.post("/queries/run", json=payload)
    assert response.status_code == 200, response.text
    return response.json()

def failed_rules(body: dict) -> list[str]:
    return [validation["rule_code"] for validation in body["validations"] if not validation["passed"]]

def test_returns_server_version(engine: Engine, adapter: DatabaseAdapter) -> None:
    assert engine.version_marker in adapter.test()

@pytest.mark.parametrize(("changes", "code"), [
    ({"password": "wrong"}, "authentication_failed"),
    ({"password": None}, "password_required"),
    ({"port": 1}, "connection_failed")
])
def test_connection_error_codes(engine: Engine, changes: dict, code: str) -> None:
    with pytest.raises(TargetDatabaseError) as raised:
        ADAPTERS[engine.database_type](replace(engine_target(engine), **changes)).test()
    assert raised.value.code == code
    assert raised.value.message

@pytest.mark.parametrize(("engine", "code"), [
    ("mysql", "permission_denied"),
    ("mariadb", "permission_denied"),
    ("sqlserver", "database_not_found")
], indirect=["engine"])
def test_unknown_database_error_code(engine: Engine, code: str) -> None:
    with pytest.raises(TargetDatabaseError) as raised:
        ADAPTERS[engine.database_type](replace(engine_target(engine), database_name="missing")).test()
    assert raised.value.code == code

def test_unknown_column_error_code(adapter: DatabaseAdapter) -> None:
    with pytest.raises(TargetDatabaseError) as raised:
        adapter.execute("SELECT missing FROM region", 1)
    assert raised.value.code == "unknown_object"

def test_reads_catalog(engine: Engine, adapter: DatabaseAdapter) -> None:
    catalog = adapter.read_catalog()
    tables = {table.table_name: table for table in catalog.tables}
    assert catalog.search_path == [engine.schema_name]
    assert sorted(tables) == TABLE_NAMES
    assert {table.schema_name for table in catalog.tables} == {engine.schema_name}
    assert tables["customer"].primary_key == ["customer_id"]
    assert tables["customer"].unique_constraints == [["email"]]
    assert tables["customer_tag"].primary_key == ["customer_id", "tag_id"]
    assert tables["city"].foreign_keys == [CatalogForeignKey(
        name="fk_city_region",
        columns=["region_id"],
        referenced_schema=engine.schema_name,
        referenced_table="region",
        referenced_columns=["region_id"]
    )]
    assert "char" in next(column.data_type for column in tables["customer"].columns if column.name == "email")
    assert tables["region"].estimated_row_count is not None

def test_er_cardinalities(engine: Engine, adapter: DatabaseAdapter) -> None:
    diagram = build_er_diagram(adapter.read_catalog())
    edges = {edge.id: edge for edge in diagram.edges}
    junctions = [node.table_name for node in diagram.nodes if node.is_junction]
    assert edges[f"{engine.schema_name}.city.fk_city_region"].label == "1:N"
    assert junctions == ["customer_tag"]
    assert edges[f"{engine.schema_name}.customer_tag.many_to_many"].label == "N:M"

def test_group_by_query_runs_with_analysis(client: TestClient, engine_connection: dict) -> None:
    body = run(client, engine_connection["connection_id"], GROUP_BY_SQL)
    assert body["status"] == "succeeded", body["error_message"]
    assert body["rows"] == [["Akdeniz", 2], ["Ege", 2], ["Marmara", 2]]
    assert body["analysis"] is not None
    assert body["validations"][-2]["rule_code"] == "explain_cost"

def test_small_max_rows_truncates(adapter: DatabaseAdapter) -> None:
    result = adapter.execute("SELECT customer_id FROM customer", SMALL_MAX_ROWS)
    assert (len(result.rows), result.truncated) == (SMALL_MAX_ROWS, True)
    assert adapter.execute(COUNT_REGIONS, 1).rows == [(REGION_COUNT,)]

def test_insert_fails_in_database(engine: Engine, adapter: DatabaseAdapter) -> None:
    with pytest.raises(TargetDatabaseError) as raised:
        adapter.execute(INSERT_REGION, 1)
    assert engine.write_error_marker in raised.value.message
    assert raised.value.code == "permission_denied"
    assert adapter.execute(COUNT_REGIONS, 1).rows == [(REGION_COUNT,)]

@pytest.mark.parametrize("engine", ["mysql", "mariadb"], indirect=True)
def test_reader_role_cannot_write(engine: Engine) -> None:
    credentials = {"user": READER_USER, "password": READER_PASSWORD, "database": DATABASE_NAME}
    with pymysql.connect(host=ENGINE_HOST, port=engine.port, **credentials) as connection:
        with pytest.raises(pymysql.err.OperationalError) as raised, connection.cursor() as cursor:
            cursor.execute(INSERT_REGION)
    assert raised.value.args[0] == TABLE_ACCESS_DENIED

@pytest.mark.parametrize("engine", ["mysql", "mariadb"], indirect=True)
def test_read_only_transaction_blocks_privileged_writes(engine: Engine) -> None:
    privileged = ADAPTERS[engine.database_type](engine_target(engine, ROOT_USER, ROOT_PASSWORD))
    with pytest.raises(TargetDatabaseError) as raised:
        privileged.execute(INSERT_REGION, 1)
    assert READ_ONLY_TRANSACTION_ERROR in raised.value.message
    assert privileged.execute(COUNT_REGIONS, 1).rows == [(REGION_COUNT,)]

def test_long_query_times_out(engine: Engine, adapter: DatabaseAdapter, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(engine.module, "settings", settings.model_copy(update={"query_timeout_seconds": SHORT_TIMEOUT_SECONDS}))
    with pytest.raises(TargetTimeoutError):
        adapter.execute(engine.sleep_sql, 1)

def test_explain_returns_plan(adapter: DatabaseAdapter) -> None:
    assert adapter.explain("SELECT name FROM region WHERE region_id = 1").strip()

def test_index_detects_email(index: Callable[[int], dict], engine_connection: dict, app_db: psycopg.Connection) -> None:
    connection_id = engine_connection["connection_id"]
    assert sync_counts(index(connection_id)) == (len(TABLE_NAMES), 1)
    assert app_db.execute(SELECT_DETECTED_COLUMNS, (connection_id,)).fetchall() == [("customer", "email")]
    summary = app_db.execute(SELECT_CUSTOMER_SUMMARY, (connection_id,)).fetchone()[0]
    assert "values: Bireysel, Kurumsal, Premium" in summary
    assert "example.test" not in summary

@pytest.mark.parametrize("engine", ["sqlserver"], indirect=True)
def test_sqlserver_names_are_case_insensitive(client: TestClient, index: Callable[[int], dict], engine_connection: dict) -> None:
    connection_id = engine_connection["connection_id"]
    assert run(client, connection_id, "SELECT NAME FROM DBO.REGION ORDER BY NAME")["rows"] == [["Akdeniz"], ["Ege"], ["Marmara"]]
    index(connection_id)
    assert failed_rules(run(client, connection_id, "SELECT EMAIL FROM CUSTOMER", "agent")) == ["sensitive_columns"]

@pytest.mark.parametrize("engine", ["mysql", "mariadb"], indirect=True)
def test_mysql_table_names_are_case_sensitive(client: TestClient, engine_connection: dict, adapter: DatabaseAdapter) -> None:
    assert failed_rules(run(client, engine_connection["connection_id"], "SELECT name FROM REGION")) == ["known_objects"]
    with pytest.raises(TargetDatabaseError):
        adapter.execute("SELECT name FROM REGION", 1)

@pytest.mark.parametrize("engine", ["mysql", "mariadb"], indirect=True)
def test_mysql_column_names_are_stricter_than_server(client: TestClient, engine_connection: dict, adapter: DatabaseAdapter) -> None:
    assert failed_rules(run(client, engine_connection["connection_id"], "SELECT NAME FROM region")) == ["known_objects"]
    assert len(adapter.execute("SELECT NAME FROM region", REGION_COUNT).rows) == REGION_COUNT
