from collections.abc import Iterator
from dataclasses import dataclass
from typing import Annotated
from cryptography.fernet import Fernet
from fastapi import Depends, Request
from psycopg import Connection
from psycopg_pool import ConnectionPool
from .settings import Settings

POOL_MIN_SIZE = 1
POOL_MAX_SIZE = 10
TOKEN_ENCODING = "utf-8"

@dataclass(frozen=True)
class PasswordCipher:
    key: str

    def encrypt(self, password: str) -> bytes:
        return Fernet(self.key).encrypt(password.encode(TOKEN_ENCODING))

    def decrypt(self, token: bytes) -> str:
        return Fernet(self.key).decrypt(token).decode(TOKEN_ENCODING)

def open_pool(settings: Settings) -> ConnectionPool:
    pool = ConnectionPool(
        kwargs={
            "host": settings.app_db_host,
            "port": settings.app_db_port,
            "dbname": settings.app_db_name,
            "user": settings.app_db_user,
            "password": settings.app_db_password.get_secret_value()
        },
        min_size=POOL_MIN_SIZE,
        max_size=POOL_MAX_SIZE,
        open=False
    )
    pool.open(wait=True)
    return pool

def get_connection(request: Request) -> Iterator[Connection]:
    with request.app.state.pool.connection() as connection:
        yield connection

def get_pool(request: Request) -> ConnectionPool:
    return request.app.state.pool

def get_cipher(request: Request) -> PasswordCipher:
    return request.app.state.cipher

DatabaseConnection = Annotated[Connection, Depends(get_connection)]
DatabasePool = Annotated[ConnectionPool, Depends(get_pool)]
Cipher = Annotated[PasswordCipher, Depends(get_cipher)]
