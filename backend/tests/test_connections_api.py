from collections.abc import Callable
import psycopg
import pytest
from cryptography.fernet import Fernet, InvalidToken
from fastapi.testclient import TestClient
from app.dependencies import PasswordCipher

MISSING_CONNECTION_ID = 2147483647
INSERT_TABLE_CARD = """
    INSERT INTO app.table_card (connection_profile_id, schema_name, table_name, summary, grain)
    VALUES (%s, 'retail', %s, 'Summary', 'One row per item.')
"""
SECRET_FIELDS = {"password", "encrypted_password"}
PASSWORD = "s3cret-pässword"

def assert_no_secrets(body: dict) -> None:
    assert SECRET_FIELDS.isdisjoint(body)

def test_list_database_types(client: TestClient) -> None:
    response = client.get("/database-types")
    assert response.status_code == 200
    types = {item["code"]: item for item in response.json()}
    assert types["postgresql"] == {"code": "postgresql", "display_name": "PostgreSQL", "default_port": 5432}
    assert types["sqlite"]["default_port"] is None

def test_list_connections(client: TestClient, create_connection: Callable[..., dict]) -> None:
    created = create_connection()
    response = client.get("/connections")
    assert response.status_code == 200
    names = {item["name"] for item in response.json()}
    assert created["name"] in names
    for item in response.json():
        assert_no_secrets(item)

def test_get_connection(client: TestClient, create_connection: Callable[..., dict]) -> None:
    created = create_connection()
    response = client.get(f"/connections/{created['connection_id']}")
    assert response.status_code == 200
    assert response.json() == created

def test_table_count_comes_from_table_cards(
    client: TestClient,
    create_connection: Callable[..., dict],
    app_db: psycopg.Connection
) -> None:
    created = create_connection()
    assert created["table_count"] is None
    for table_name in ("orders", "customers"):
        app_db.execute(INSERT_TABLE_CARD, (created["connection_id"], table_name))
    listed = {item["connection_id"]: item for item in client.get("/connections").json()}
    assert listed[created["connection_id"]]["table_count"] == 2

def test_create_connection_with_password(create_connection: Callable[..., dict]) -> None:
    created = create_connection(password="hunter2", username="analyst")
    assert_no_secrets(created)
    assert created["has_password"] is True
    assert created["is_read_only"] is True
    assert created["database_type"] == "postgresql"
    assert created["username"] == "analyst"

def test_create_connection_without_password(create_connection: Callable[..., dict]) -> None:
    created = create_connection(database_type="sqlite", host=None, port=None, database_name="/data/local.db")
    assert_no_secrets(created)
    assert created["has_password"] is False
    assert created["host"] is None

def test_update_connection(client: TestClient, create_connection: Callable[..., dict], unique_name: Callable[[], str]) -> None:
    created = create_connection()
    new_name = unique_name()
    response = client.patch(f"/connections/{created['connection_id']}", json={"name": new_name, "port": 6543, "password": "new-secret"})
    assert response.status_code == 200
    body = response.json()
    assert_no_secrets(body)
    assert body["name"] == new_name
    assert body["port"] == 6543
    assert body["host"] == created["host"]
    assert body["has_password"] is True
    assert body["updated_at"] > created["updated_at"]

def test_update_keeps_password_when_not_given(client: TestClient, create_connection: Callable[..., dict]) -> None:
    created = create_connection(password="hunter2")
    response = client.patch(f"/connections/{created['connection_id']}", json={"database_name": "archive"})
    assert response.status_code == 200
    assert response.json()["has_password"] is True

@pytest.mark.parametrize("changes", [{"host": "other.example.test"}, {"port": 6543}, {"username": "other"}])
def test_changed_login_needs_the_password_again(client: TestClient, create_connection: Callable[..., dict], changes: dict) -> None:
    path = f"/connections/{create_connection(username='analyst', password='hunter2')['connection_id']}"
    response = client.patch(path, json=changes)
    assert (response.status_code, "password again" in response.json()["detail"]) == (422, True)
    assert client.patch(path, json=changes | {"password": "new-secret"}).status_code == 200

def test_connection_without_password_can_change_login(client: TestClient, create_connection: Callable[..., dict]) -> None:
    assert client.patch(f"/connections/{create_connection()['connection_id']}", json={"host": "other.example.test"}).status_code == 200

def test_switching_to_a_file_database_needs_no_password(client: TestClient, create_connection: Callable[..., dict]) -> None:
    created = create_connection(username="analyst", password="hunter2")
    changes = {"database_type": "sqlite", "host": None, "port": None, "username": None, "database_name": "/data/local.db"}
    assert client.patch(f"/connections/{created['connection_id']}", json=changes).status_code == 200

def test_update_ignores_read_only_flag(client: TestClient, create_connection: Callable[..., dict]) -> None:
    created = create_connection()
    response = client.patch(f"/connections/{created['connection_id']}", json={"is_read_only": False})
    assert response.status_code == 200
    assert response.json()["is_read_only"] is True

def test_delete_connection(client: TestClient, create_connection: Callable[..., dict]) -> None:
    created = create_connection()
    response = client.delete(f"/connections/{created['connection_id']}")
    assert response.status_code == 204
    assert client.get(f"/connections/{created['connection_id']}").status_code == 404

def test_missing_connection_returns_404(client: TestClient) -> None:
    assert client.get(f"/connections/{MISSING_CONNECTION_ID}").status_code == 404
    assert client.patch(f"/connections/{MISSING_CONNECTION_ID}", json={"name": "unused"}).status_code == 404
    assert client.delete(f"/connections/{MISSING_CONNECTION_ID}").status_code == 404

def test_duplicate_name_returns_409(client: TestClient, create_connection: Callable[..., dict]) -> None:
    first = create_connection()
    second = create_connection()
    payload = {"database_type": "postgresql", "name": first["name"], "database_name": "sales"}
    assert client.post("/connections", json=payload).status_code == 409
    assert client.patch(f"/connections/{second['connection_id']}", json={"name": first["name"]}).status_code == 409

def test_unknown_database_type_returns_422(client: TestClient, create_connection: Callable[..., dict], unique_name: Callable[[], str]) -> None:
    payload = {"database_type": "oracle", "name": unique_name(), "database_name": "sales"}
    assert client.post("/connections", json=payload).status_code == 422
    created = create_connection()
    assert client.patch(f"/connections/{created['connection_id']}", json={"database_type": "oracle"}).status_code == 422

def test_host_without_port_returns_422(client: TestClient, unique_name: Callable[[], str]) -> None:
    payload = {"database_type": "postgresql", "name": unique_name(), "host": "db.example.test", "database_name": "sales"}
    response = client.post("/connections", json=payload)
    assert response.status_code == 422
    assert "host and port" in response.text

def test_port_out_of_range_returns_422(client: TestClient, unique_name: Callable[[], str]) -> None:
    payload = {"database_type": "postgresql", "name": unique_name(), "host": "db.example.test", "port": 70000, "database_name": "sales"}
    assert client.post("/connections", json=payload).status_code == 422

def test_update_clearing_host_alone_returns_422(client: TestClient, create_connection: Callable[..., dict]) -> None:
    created = create_connection()
    assert client.patch(f"/connections/{created['connection_id']}", json={"host": None}).status_code == 422

def test_encrypt_decrypt_round_trip() -> None:
    cipher = PasswordCipher(Fernet.generate_key().decode())
    token = cipher.encrypt(PASSWORD)
    assert token != PASSWORD.encode()
    assert cipher.decrypt(token) == PASSWORD

def test_decrypt_with_wrong_key_fails() -> None:
    token = PasswordCipher(Fernet.generate_key().decode()).encrypt(PASSWORD)
    with pytest.raises(InvalidToken):
        PasswordCipher(Fernet.generate_key().decode()).decrypt(token)
