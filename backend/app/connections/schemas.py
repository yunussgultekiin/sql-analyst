from datetime import datetime
from typing import Annotated, Self
from pydantic import BaseModel, Field, SecretStr, model_validator
from ..adapters.protocol import ErrorCode

MIN_PORT = 1
MAX_PORT = 65535

Port = Annotated[int, Field(ge=MIN_PORT, le=MAX_PORT)]

class DatabaseTypeResponse(BaseModel):
    code: str
    display_name: str
    default_port: int | None

class ConnectionSettings(BaseModel):
    database_type: str
    host: str | None = None
    port: Port | None = None
    database_name: str
    username: str | None = None
    password: SecretStr | None = None

    @model_validator(mode="after")
    def require_host_and_port_together(self) -> Self:
        if (self.host is None) != (self.port is None):
            raise ValueError("host and port must be provided together")
        return self

class ConnectionCreate(ConnectionSettings):
    name: str

class ConnectionTestRequest(ConnectionSettings):
    connection_id: int | None = None

class ConnectionUpdate(BaseModel):
    database_type: str | None = None
    name: str | None = None
    host: str | None = None
    port: Port | None = None
    database_name: str | None = None
    username: str | None = None
    password: SecretStr | None = None

class ConnectionResponse(BaseModel):
    connection_id: int
    name: str
    database_type: str
    host: str | None
    port: int | None
    database_name: str
    username: str | None
    is_read_only: bool
    has_password: bool
    created_at: datetime
    updated_at: datetime
    ai_prepared_at: datetime | None
    table_count: int | None

class ConnectionTestResponse(BaseModel):
    success: bool
    message: str
    error_code: ErrorCode | None
    server_version: str | None
    elapsed_ms: int
