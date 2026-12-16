from dataclasses import dataclass, field
from psycopg import Connection
from psycopg.rows import class_row
from .schemas import ConnectionCreate, ConnectionResponse, DatabaseTypeResponse

CONNECTION_COLUMNS = """
    cp.connection_profile_id AS connection_id, cp.name, dt.code AS database_type, cp.host, cp.port, cp.database_name, cp.username,
    cp.is_read_only, cp.encrypted_password IS NOT NULL AS has_password, cp.created_at, cp.updated_at,
    (
        SELECT max(e.embedded_at)
        FROM app.table_card AS tc
        JOIN app.table_card_embedding AS e USING (table_card_id)
        WHERE tc.connection_profile_id = cp.connection_profile_id
    ) AS ai_prepared_at,
    (
        SELECT nullif(count(*), 0)
        FROM app.table_card AS tc
        WHERE tc.connection_profile_id = cp.connection_profile_id
    ) AS table_count
"""

SELECT_DATABASE_TYPES = "SELECT code, display_name, default_port FROM app.database_type ORDER BY display_name"

SELECT_CONNECTIONS = f"""
    SELECT {CONNECTION_COLUMNS}
    FROM app.connection_profile AS cp
    JOIN app.database_type AS dt USING (database_type_id)
    ORDER BY cp.name
"""

SELECT_CONNECTION = f"""
    SELECT {CONNECTION_COLUMNS}
    FROM app.connection_profile AS cp
    JOIN app.database_type AS dt USING (database_type_id)
    WHERE cp.connection_profile_id = %s
"""

LOCK_CONNECTION = f"{SELECT_CONNECTION} FOR UPDATE OF cp"

INSERT_CONNECTION = f"""
    WITH cp AS (
        INSERT INTO app.connection_profile (database_type_id, name, host, port, database_name, username, encrypted_password)
        SELECT database_type_id, %s, %s, %s, %s, %s, %s
        FROM app.database_type
        WHERE code = %s
        RETURNING *
    )
    SELECT {CONNECTION_COLUMNS}
    FROM cp
    JOIN app.database_type AS dt USING (database_type_id)
"""

UPDATE_CONNECTION = f"""
    WITH cp AS (
        UPDATE app.connection_profile
        SET database_type_id = new_type.database_type_id, name = %s, host = %s, port = %s, database_name = %s, username = %s,
            encrypted_password = COALESCE(%s, encrypted_password), updated_at = now()
        FROM app.database_type AS new_type
        WHERE new_type.code = %s AND connection_profile_id = %s
        RETURNING connection_profile.*
    )
    SELECT {CONNECTION_COLUMNS}
    FROM cp
    JOIN app.database_type AS dt USING (database_type_id)
"""

SELECT_CONNECTION_TARGET = """
    SELECT dt.code AS database_type, dt.sql_dialect, cp.host, cp.port, cp.database_name, cp.username, cp.encrypted_password
    FROM app.connection_profile AS cp
    JOIN app.database_type AS dt USING (database_type_id)
    WHERE cp.connection_profile_id = %s
"""

DELETE_CONNECTION = "DELETE FROM app.connection_profile WHERE connection_profile_id = %s"

CONNECTION_NOT_FOUND = "Connection not found"

class ConnectionNotFoundError(Exception):
    def __init__(self) -> None:
        super().__init__(CONNECTION_NOT_FOUND)

@dataclass(frozen=True)
class StoredConnectionTarget:
    database_type: str
    sql_dialect: str
    host: str | None
    port: int | None
    database_name: str
    username: str | None
    encrypted_password: bytes | None = field(repr=False)

@dataclass(frozen=True)
class ConnectionRepository:
    connection: Connection

    def list_database_types(self) -> list[DatabaseTypeResponse]:
        with self.connection.cursor(row_factory=class_row(DatabaseTypeResponse)) as cursor:
            return cursor.execute(SELECT_DATABASE_TYPES).fetchall()

    def list_connections(self) -> list[ConnectionResponse]:
        with self.connection.cursor(row_factory=class_row(ConnectionResponse)) as cursor:
            return cursor.execute(SELECT_CONNECTIONS).fetchall()

    def get(self, connection_id: int) -> ConnectionResponse | None:
        with self.connection.cursor(row_factory=class_row(ConnectionResponse)) as cursor:
            return cursor.execute(SELECT_CONNECTION, (connection_id,)).fetchone()

    def get_target(self, connection_id: int) -> StoredConnectionTarget | None:
        with self.connection.cursor(row_factory=class_row(StoredConnectionTarget)) as cursor:
            return cursor.execute(SELECT_CONNECTION_TARGET, (connection_id,)).fetchone()

    def lock(self, connection_id: int) -> ConnectionResponse | None:
        with self.connection.cursor(row_factory=class_row(ConnectionResponse)) as cursor:
            return cursor.execute(LOCK_CONNECTION, (connection_id,)).fetchone()

    def create(self, values: ConnectionCreate, encrypted_password: bytes | None) -> ConnectionResponse | None:
        parameters = (
            values.name,
            values.host,
            values.port,
            values.database_name,
            values.username,
            encrypted_password,
            values.database_type
        )
        with self.connection.cursor(row_factory=class_row(ConnectionResponse)) as cursor:
            return cursor.execute(INSERT_CONNECTION, parameters).fetchone()

    def update(self, connection_id: int, values: ConnectionCreate, encrypted_password: bytes | None) -> ConnectionResponse | None:
        parameters = (
            values.name,
            values.host,
            values.port,
            values.database_name,
            values.username,
            encrypted_password,
            values.database_type,
            connection_id
        )
        with self.connection.cursor(row_factory=class_row(ConnectionResponse)) as cursor:
            return cursor.execute(UPDATE_CONNECTION, parameters).fetchone()

    def delete(self, connection_id: int) -> bool:
        return self.connection.execute(DELETE_CONNECTION, (connection_id,)).rowcount > 0
