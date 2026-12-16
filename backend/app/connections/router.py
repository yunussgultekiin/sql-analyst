import time
from fastapi import APIRouter, HTTPException, status
from fastapi.exceptions import RequestValidationError
from psycopg.errors import UniqueViolation
from pydantic import SecretStr, ValidationError
from ..adapters.protocol import ConnectionTarget, TargetDatabaseError, elapsed_ms
from ..adapters.registry import ADAPTERS, decrypt_target
from ..dependencies import Cipher, DatabaseConnection, PasswordCipher
from .repository import ConnectionNotFoundError, ConnectionRepository, StoredConnectionTarget
from .schemas import (
    ConnectionCreate,
    ConnectionResponse,
    ConnectionSettings,
    ConnectionTestRequest,
    ConnectionTestResponse,
    ConnectionUpdate,
    DatabaseTypeResponse
)

EDITABLE_FIELDS = {"database_type", "name", "host", "port", "database_name", "username"}
DUPLICATE_NAME = "A connection with this name already exists"
UNKNOWN_DATABASE_TYPE = "Unknown database type: {code}"
PASSWORD_REQUIRED = "Enter the password again because the server, port or user changed"
CONNECTION_SUCCEEDED = "Connection succeeded"

router = APIRouter()

def encrypt_password(cipher: PasswordCipher, password: SecretStr | None) -> bytes | None:
    if password is None:
        return None
    return cipher.encrypt(password.get_secret_value())

def same_login(stored: ConnectionResponse | StoredConnectionTarget, requested: ConnectionSettings) -> bool:
    return (stored.host, stored.port, stored.username) == (requested.host, requested.port, requested.username)

def saved_password(request: ConnectionTestRequest, connection: DatabaseConnection, cipher: PasswordCipher) -> str | None:
    if request.connection_id is None:
        return None
    stored = ConnectionRepository(connection).get_target(request.connection_id)
    if stored is None:
        raise ConnectionNotFoundError
    return decrypt_target(stored, cipher).password if same_login(stored, request) else None

def merge_update(current: ConnectionResponse, changes: ConnectionUpdate) -> ConnectionCreate:
    try:
        return ConnectionCreate.model_validate(current.model_dump(include=EDITABLE_FIELDS) | changes.model_dump(exclude_unset=True))
    except ValidationError as error:
        raise RequestValidationError(error.errors(include_url=False, include_context=False)) from error

@router.get("/database-types", response_model=list[DatabaseTypeResponse])
def list_database_types(connection: DatabaseConnection) -> list[DatabaseTypeResponse]:
    return ConnectionRepository(connection).list_database_types()

@router.get("/connections", response_model=list[ConnectionResponse])
def list_connections(connection: DatabaseConnection) -> list[ConnectionResponse]:
    return ConnectionRepository(connection).list_connections()

@router.post("/connections/test", response_model=ConnectionTestResponse)
def test_connection(request: ConnectionTestRequest, connection: DatabaseConnection, cipher: Cipher) -> ConnectionTestResponse:
    if request.database_type not in ADAPTERS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, UNKNOWN_DATABASE_TYPE.format(code=request.database_type))
    target = ConnectionTarget(
        database_type=request.database_type,
        host=request.host,
        port=request.port,
        database_name=request.database_name,
        username=request.username,
        password=saved_password(request, connection, cipher) if request.password is None else request.password.get_secret_value()
    )
    started_at = time.perf_counter()
    try:
        server_version = ADAPTERS[target.database_type](target).test()
    except TargetDatabaseError as error:
        return ConnectionTestResponse(
            success=False,
            message=error.message,
            error_code=error.code,
            server_version=None,
            elapsed_ms=elapsed_ms(started_at)
        )
    return ConnectionTestResponse(
        success=True,
        message=CONNECTION_SUCCEEDED,
        error_code=None,
        server_version=server_version,
        elapsed_ms=elapsed_ms(started_at)
    )

@router.get("/connections/{connection_id}", response_model=ConnectionResponse)
def get_connection(connection_id: int, connection: DatabaseConnection) -> ConnectionResponse:
    found = ConnectionRepository(connection).get(connection_id)
    if found is None:
        raise ConnectionNotFoundError
    return found

@router.post("/connections", response_model=ConnectionResponse, status_code=status.HTTP_201_CREATED)
def create_connection(payload: ConnectionCreate, connection: DatabaseConnection, cipher: Cipher) -> ConnectionResponse:
    try:
        created = ConnectionRepository(connection).create(payload, encrypt_password(cipher, payload.password))
    except UniqueViolation as error:
        raise HTTPException(status.HTTP_409_CONFLICT, DUPLICATE_NAME) from error
    if created is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, UNKNOWN_DATABASE_TYPE.format(code=payload.database_type))
    return created

@router.patch("/connections/{connection_id}", response_model=ConnectionResponse)
def update_connection(connection_id: int, changes: ConnectionUpdate, connection: DatabaseConnection, cipher: Cipher) -> ConnectionResponse:
    repository = ConnectionRepository(connection)
    current = repository.lock(connection_id)
    if current is None:
        raise ConnectionNotFoundError
    values = merge_update(current, changes)
    if current.has_password and values.password is None and values.host is not None and not same_login(current, values):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, PASSWORD_REQUIRED)
    try:
        updated = repository.update(connection_id, values, encrypt_password(cipher, values.password))
    except UniqueViolation as error:
        raise HTTPException(status.HTTP_409_CONFLICT, DUPLICATE_NAME) from error
    if updated is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, UNKNOWN_DATABASE_TYPE.format(code=values.database_type))
    return updated

@router.delete("/connections/{connection_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_connection(connection_id: int, connection: DatabaseConnection) -> None:
    if not ConnectionRepository(connection).delete(connection_id):
        raise ConnectionNotFoundError
