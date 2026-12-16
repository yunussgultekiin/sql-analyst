import socket
from collections.abc import Callable
import pytest
from fastapi.testclient import TestClient
from tests.conftest import RETAIL_HOST, RETAIL_PORT

LOOPBACK = "127.0.0.1"
MISSING_CONNECTION_ID = 2147483647
CATALOG_ENDPOINTS = ("schema", "er")

def other_name_of_retail_host() -> str:
    address = socket.gethostbyname(RETAIL_HOST)
    return "localhost" if address == RETAIL_HOST else address

def unused_port() -> int:
    with socket.socket() as probe:
        probe.bind((LOOPBACK, 0))
        return probe.getsockname()[1]

def test_retail_connection_endpoints(client: TestClient, retail_connection: dict, analyst_password: str) -> None:
    connection_id = retail_connection["connection_id"]
    schema_response = client.get(f"/connections/{connection_id}/schema")
    assert schema_response.status_code == 200
    assert {table["schema_name"] for table in schema_response.json()["tables"]} == {"retail"}
    er_response = client.get(f"/connections/{connection_id}/er")
    assert er_response.status_code == 200
    labels = {(edge["target_table"], edge["source_table"]): edge["label"] for edge in er_response.json()["edges"]}
    assert labels[("retail.region", "retail.city")] == "1:N"
    for response in (schema_response, er_response):
        assert analyst_password not in response.text
        assert "password" not in response.text

def test_unreachable_host_returns_502(client: TestClient, create_connection: Callable[..., dict]) -> None:
    created = create_connection(host=RETAIL_HOST, port=unused_port(), database_name="retail", username="analyst")
    response = client.get(f"/connections/{created['connection_id']}/schema")
    assert response.status_code == 502
    assert response.json()["detail"]
    assert response.json()["error_code"] == "connection_failed"

def check(client: TestClient, **overrides: object) -> dict:
    payload = {"database_type": "postgresql", "host": RETAIL_HOST, "port": RETAIL_PORT, "database_name": "retail", "username": "analyst"}
    response = client.post("/connections/test", json=payload | overrides)
    assert response.status_code == 200, response.text
    return response.json()

def test_unsaved_connection_is_tested_without_saving(client: TestClient, analyst_password: str) -> None:
    total = len(client.get("/connections").json())
    body = check(client, password=analyst_password)
    assert (body["success"], body["error_code"]) == (True, None)
    assert body["server_version"].startswith("16.")
    assert body["elapsed_ms"] >= 0
    assert len(client.get("/connections").json()) == total

def test_unsaved_connection_reports_error_code(client: TestClient) -> None:
    body = check(client)
    assert (body["success"], body["error_code"]) == (False, "password_required")
    assert body["message"]

def test_wrong_password_is_not_repeated_in_the_answer(client: TestClient) -> None:
    body = check(client, password="not-the-password")
    assert (body["success"], body["error_code"], body["server_version"]) == (False, "authentication_failed", None)
    assert "not-the-password" not in str(body)

def test_saved_password_is_used_for_the_same_server_and_user(client: TestClient, retail_connection: dict) -> None:
    connection_id = retail_connection["connection_id"]
    assert check(client, connection_id=connection_id)["success"] is True
    assert check(client, connection_id=connection_id, password="wrong")["error_code"] == "authentication_failed"

@pytest.mark.parametrize("changes", [{"host": other_name_of_retail_host()}, {"username": "nl2sql_agent"}])
def test_saved_password_is_not_sent_elsewhere(client: TestClient, retail_connection: dict, changes: dict) -> None:
    assert check(client, connection_id=retail_connection["connection_id"], **changes)["error_code"] == "password_required"

def test_saved_password_is_not_used_for_another_port(client: TestClient, create_connection: Callable[..., dict], analyst_password: str) -> None:
    saved = create_connection(host=RETAIL_HOST, port=unused_port(), database_name="retail", username="analyst", password=analyst_password)
    assert check(client, connection_id=saved["connection_id"])["error_code"] == "password_required"

@pytest.mark.parametrize(("overrides", "status_code"), [({"connection_id": MISSING_CONNECTION_ID}, 404), ({"database_type": "oracle"}, 422)])
def test_unsaved_connection_rejects_unknown_references(client: TestClient, overrides: dict, status_code: int) -> None:
    payload = {"database_type": "postgresql", "host": RETAIL_HOST, "port": RETAIL_PORT, "database_name": "retail"}
    assert client.post("/connections/test", json=payload | overrides).status_code == status_code

@pytest.mark.parametrize("endpoint", CATALOG_ENDPOINTS)
def test_missing_connection_returns_404(client: TestClient, endpoint: str) -> None:
    assert client.get(f"/connections/{MISSING_CONNECTION_ID}/{endpoint}").status_code == 404
