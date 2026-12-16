from collections.abc import Callable
from dataclasses import dataclass
from psycopg import Connection
from ..connections.repository import ConnectionNotFoundError, ConnectionRepository, StoredConnectionTarget
from ..dependencies import PasswordCipher
from .mysql import MysqlAdapter
from .postgres import PostgresAdapter
from .protocol import ConnectionTarget, DatabaseAdapter
from .sqlite import SqliteAdapter
from .sqlserver import SqlServerAdapter

ADAPTERS: dict[str, Callable[[ConnectionTarget], DatabaseAdapter]] = {
    "postgresql": PostgresAdapter,
    "mysql": MysqlAdapter,
    "mariadb": MysqlAdapter,
    "sqlite": SqliteAdapter,
    "sqlserver": SqlServerAdapter
}

@dataclass(frozen=True)
class OpenedAdapter:
    adapter: DatabaseAdapter
    dialect: str

def decrypt_target(stored: StoredConnectionTarget, cipher: PasswordCipher) -> ConnectionTarget:
    return ConnectionTarget(
        database_type=stored.database_type,
        host=stored.host,
        port=stored.port,
        database_name=stored.database_name,
        username=stored.username,
        password=None if stored.encrypted_password is None else cipher.decrypt(stored.encrypted_password)
    )

def open_adapter(connection: Connection, cipher: PasswordCipher, connection_id: int) -> OpenedAdapter:
    stored = ConnectionRepository(connection).get_target(connection_id)
    if stored is None:
        raise ConnectionNotFoundError
    return OpenedAdapter(adapter=ADAPTERS[stored.database_type](decrypt_target(stored, cipher)), dialect=stored.sql_dialect)
