from collections.abc import Callable
import psycopg
import pytest
from fastapi.testclient import TestClient
from app.settings import settings

MISSING_ID = 2147483647
ALL_RULES = ["single_statement", "read_only", "known_objects", "sensitive_columns", "explain_cost", "row_limit"]
REGION_QUERY = "SELECT region_id, name FROM retail.region ORDER BY region_id"
AGENT_QUESTION = "List the regions"
INSERT_AGENT_RUN = """
    INSERT INTO app.agent_run (
        connection_profile_id, question, outcome, provider, model, prompt_tokens, completion_tokens, latency_ms, attempts
    )
    VALUES (%s, 'List the regions', 'sql', 'openai', 'test-model', 100, 20, 900, 2)
    RETURNING agent_run_id
"""

def run(client: TestClient, connection_id: int, sql: str, **extra: object) -> dict:
    response = client.post("/queries/run", json={"connection_id": connection_id, "sql": sql} | extra)
    assert response.status_code == 200, response.text
    return response.json()

def rules(body: dict) -> dict[str, bool]:
    return {validation["rule_code"]: validation["passed"] for validation in body["validations"]}

def test_successful_select(client: TestClient, retail_connection: dict) -> None:
    body = run(client, retail_connection["connection_id"], REGION_QUERY)
    assert body["status"] == "succeeded"
    assert [column["name"] for column in body["columns"]] == ["region_id", "name"]
    assert body["rows"][0][0] == 1
    assert body["row_count"] == len(body["rows"]) == 4
    assert body["truncated"] is False
    assert (body["error_message"], body["error_code"]) == (None, None)
    assert "cost=" in body["plan"]
    assert body["duration_ms"] >= 0
    assert [validation["rule_code"] for validation in body["validations"]] == ALL_RULES
    assert all(rules(body).values())
    history = client.get(f"/history/{body['query_history_id']}").json()
    assert history["status"] == "succeeded"
    assert history["sql_text"] == REGION_QUERY
    assert history["row_count"] == 4

def messages(body: dict) -> dict[str, str]:
    return {validation["rule_code"]: validation["message"] for validation in body["validations"]}

@pytest.mark.parametrize(("sql", "returned"), [
    ("SELECT name FROM retail.region WHERE region_id = 1", "Returned 1 row"),
    (REGION_QUERY, "Returned 4 rows")
])
def test_check_messages_are_plain(client: TestClient, retail_connection: dict, sql: str, returned: str) -> None:
    body = run(client, retail_connection["connection_id"], sql)
    assert (messages(body)["explain_cost"], messages(body)["row_limit"]) == ("Query plan checked", returned)
    assert "cost=" in body["plan"]

def test_plan_failure_keeps_the_database_error_out_of_checks(client: TestClient, retail_connection: dict) -> None:
    body = run(client, retail_connection["connection_id"], "SELECT no_such_function(name) FROM retail.region")
    assert messages(body)["explain_cost"] == "Query plan could not be checked"
    assert "no_such_function" in body["error_message"]

def test_large_result_is_truncated(client: TestClient, retail_connection: dict) -> None:
    body = run(client, retail_connection["connection_id"], "SELECT * FROM retail.receipt_line")
    assert body["status"] == "succeeded"
    assert body["truncated"] is True
    assert body["row_count"] == settings.max_rows
    assert rules(body)["row_limit"] is False

def test_drop_is_rejected(client: TestClient, retail_connection: dict) -> None:
    body = run(client, retail_connection["connection_id"], "DROP TABLE retail.region")
    assert body["status"] == "rejected"
    assert rules(body) == {"single_statement": True, "read_only": False}
    assert body["error_message"]
    assert body["rows"] == [] and body["row_count"] is None

def test_unknown_column_is_rejected(client: TestClient, retail_connection: dict) -> None:
    body = run(client, retail_connection["connection_id"], "SELECT nickname FROM retail.customer")
    assert body["status"] == "rejected"
    assert rules(body) == {"single_statement": True, "read_only": True, "known_objects": False}

def test_agent_cannot_read_sensitive_column(client: TestClient, sensitive_email: dict) -> None:
    body = run(client, sensitive_email["connection_id"], "SELECT email FROM retail.customer", source="agent", question="List e-mails")
    assert body["status"] == "rejected"
    assert rules(body)["sensitive_columns"] is False
    assert "retail.customer.email" in body["error_message"]
    assert body["error_code"] == "sensitive_column"
    history = client.get(f"/history/{body['query_history_id']}").json()
    assert (history["source"], history["question"]) == ("agent", "List e-mails")

def test_agent_requires_question(client: TestClient, retail_connection: dict) -> None:
    payload = {"connection_id": retail_connection["connection_id"], "sql": REGION_QUERY, "source": "agent"}
    assert client.post("/queries/run", json=payload).status_code == 422

def test_runtime_error_fails(client: TestClient, retail_connection: dict) -> None:
    body = run(client, retail_connection["connection_id"], "SELECT 1 / (count(*) - count(*)) FROM retail.region")
    assert body["status"] == "failed"
    assert "division by zero" in body["error_message"]
    assert body["error_code"] == "database_error"
    assert "cost=" in body["plan"]
    assert rules(body)["explain_cost"] is True
    assert "row_limit" not in rules(body)

@pytest.mark.parametrize(("sql", "code"), [
    ("SELEC name FROM retail.region", "syntax_error"),
    ("DELETE FROM retail.region", "read_only"),
    ("SELECT nickname FROM retail.customer", "unknown_object"),
    ("SELECT no_such_function(name) FROM retail.region", "unknown_object")
])
def test_error_codes_for_failed_queries(client: TestClient, retail_connection: dict, sql: str, code: str) -> None:
    body = run(client, retail_connection["connection_id"], sql)
    assert (body["error_code"], body["plan"]) == (code, None)
    assert body["error_message"] and "\x1b" not in body["error_message"]

def test_history_pagination_and_filter(client: TestClient, retail_connection: dict, create_connection: Callable[..., dict]) -> None:
    connection_id = retail_connection["connection_id"]
    other_id = create_connection(database_type="sqlite", host=None, port=None, database_name="/nonexistent.db")["connection_id"]
    sql_texts = [f"SELECT {number} AS value" for number in range(3)]
    ids = [run(client, connection_id, sql)["query_history_id"] for sql in sql_texts]
    run(client, other_id, "SELECT 1")
    first_page = client.get("/history", params={"connection_id": connection_id, "limit": 2}).json()
    second_page = client.get("/history", params={"connection_id": connection_id, "limit": 2, "offset": 2}).json()
    assert first_page["total"] == second_page["total"] == 3
    assert [item["query_history_id"] for item in first_page["items"] + second_page["items"]] == ids[::-1]
    assert {item["connection_id"] for item in first_page["items"]} == {connection_id}
    assert client.get("/history", params={"connection_id": other_id}).json()["total"] == 1
    assert client.get("/history", params={"limit": 101}).status_code == 422

def test_history_detail(client: TestClient, retail_connection: dict) -> None:
    body = run(client, retail_connection["connection_id"], "DROP TABLE retail.region")
    detail = client.get(f"/history/{body['query_history_id']}").json()
    assert (detail["status"], detail["error_code"]) == ("rejected", "read_only")
    assert detail["validations"] == body["validations"]
    assert client.get(f"/history/{MISSING_ID}").status_code == 404

@pytest.mark.parametrize(("sql", "code"), [
    (REGION_QUERY, None),
    ("SELECT nickname FROM retail.customer", "unknown_object"),
    ("SELECT 1 / (count(*) - count(*)) FROM retail.region", "database_error")
])
def test_history_detail_has_error_code(client: TestClient, retail_connection: dict, sql: str, code: str | None) -> None:
    body = run(client, retail_connection["connection_id"], sql)
    assert client.get(f"/history/{body['query_history_id']}").json()["error_code"] == code

def test_missing_connection_returns_404(client: TestClient) -> None:
    assert client.post("/queries/run", json={"connection_id": MISSING_ID, "sql": "SELECT 1"}).status_code == 404

def test_responses_do_not_contain_password(client: TestClient, retail_connection: dict, analyst_password: str) -> None:
    connection_id = retail_connection["connection_id"]
    body = run(client, connection_id, REGION_QUERY)
    responses = [
        client.post("/queries/run", json={"connection_id": connection_id, "sql": REGION_QUERY}),
        client.get("/history", params={"connection_id": connection_id}),
        client.get(f"/history/{body['query_history_id']}")
    ]
    for response in responses:
        assert analyst_password not in response.text
        assert "password" not in response.text

def test_unqualified_table_outside_search_path_is_rejected(client: TestClient, retail_connection: dict) -> None:
    body = run(client, retail_connection["connection_id"], "SELECT name FROM region")
    assert body["status"] == "rejected"
    assert rules(body) == {"single_statement": True, "read_only": True, "known_objects": False}
    assert "did you mean retail.region?" in body["error_message"]
    assert run(client, retail_connection["connection_id"], "SELECT name FROM retail.region")["status"] == "succeeded"

def agent_run_payload(connection_id: int, agent_run_id: int) -> dict:
    return {"connection_id": connection_id, "sql": REGION_QUERY, "source": "agent", "question": AGENT_QUESTION, "agent_run_id": agent_run_id}

def test_agent_run_is_linked_to_history(
    client: TestClient,
    retail_connection: dict,
    create_connection: Callable[..., dict],
    app_db: psycopg.Connection
) -> None:
    connection_id = retail_connection["connection_id"]
    agent_run_id = app_db.execute(INSERT_AGENT_RUN, (connection_id,)).fetchone()[0]
    body = client.post("/queries/run", json=agent_run_payload(connection_id, agent_run_id)).json()
    assert body["status"] == "succeeded"
    detail = client.get(f"/history/{body['query_history_id']}").json()
    assert detail["agent_run"] == {
        "provider": "openai",
        "model": "test-model",
        "prompt_tokens": 100,
        "completion_tokens": 20,
        "attempts": 2,
        "latency_ms": 900
    }
    second = client.post("/queries/run", json=agent_run_payload(connection_id, agent_run_id))
    assert (second.status_code, second.json()["detail"]) == (422, "Agent run is already linked to a query")
    other_id = create_connection()["connection_id"]
    other_run_id = app_db.execute(INSERT_AGENT_RUN, (other_id,)).fetchone()[0]
    foreign = client.post("/queries/run", json=agent_run_payload(connection_id, other_run_id))
    assert (foreign.status_code, foreign.json()["detail"]) == (422, "Agent run belongs to another connection")
    missing = client.post("/queries/run", json=agent_run_payload(connection_id, MISSING_ID))
    assert (missing.status_code, missing.json()["detail"]) == (422, "Agent run not found")

def test_manual_query_cannot_link_agent_run(client: TestClient, retail_connection: dict, app_db: psycopg.Connection) -> None:
    connection_id = retail_connection["connection_id"]
    agent_run_id = app_db.execute(INSERT_AGENT_RUN, (connection_id,)).fetchone()[0]
    payload = {"connection_id": connection_id, "sql": REGION_QUERY, "agent_run_id": agent_run_id}
    assert client.post("/queries/run", json=payload).status_code == 422
    assert client.get("/history", params={"connection_id": connection_id}).json()["total"] == 0

def test_manual_history_has_no_agent_run(client: TestClient, retail_connection: dict) -> None:
    body = run(client, retail_connection["connection_id"], REGION_QUERY)
    assert client.get(f"/history/{body['query_history_id']}").json()["agent_run"] is None
