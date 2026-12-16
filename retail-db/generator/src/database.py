import gzip
import os
import shutil
import subprocess
from collections.abc import Iterable
from pathlib import Path
from typing import Any, Self
import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from .settings import DatabaseSettings

PG_DUMP_COMMAND = ("pg_dump", "--no-password", "--format=plain", "--encoding=UTF8", "--no-tablespaces", "--restrict-key=SqlAnalystRetailSeed")
SEED_COMPRESSION_LEVEL = 9
SEED_MODIFIED_TIME = 0

class Database:
    def __init__(self, settings: DatabaseSettings) -> None:
        self._connection = psycopg.connect(**settings.connection_parameters(), autocommit=True)

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exception_info: object) -> None:
        self._connection.close()

    def execute(self, statement: str) -> None:
        self._connection.execute(statement)

    def execute_file(self, path: Path) -> None:
        self.execute(path.read_text(encoding="utf-8"))

    def fetch_all(self, statement: str, parameters: tuple[Any, ...] | None = None) -> list[dict[str, Any]]:
        with self._connection.cursor(row_factory=dict_row) as cursor:
            cursor.execute(statement, parameters)
            return cursor.fetchall()

    def copy_rows(self, schema: str, table: str, columns: tuple[str, ...], rows: Iterable[tuple[Any, ...]]) -> None:
        statement = sql.SQL("COPY {} ({}) FROM STDIN").format(sql.Identifier(schema, table), sql.SQL(", ").join(map(sql.Identifier, columns)))
        with self._connection.cursor() as cursor, cursor.copy(statement) as copy:
            for row in rows:
                copy.write_row(row)

class SeedDumper:
    def __init__(self, settings: DatabaseSettings, seed_path: Path) -> None:
        self._settings = settings
        self._seed_path = seed_path

    def dump(self) -> int:
        self._seed_path.parent.mkdir(parents=True, exist_ok=True)
        partial_path = self._seed_path.with_name(f".{self._seed_path.name}.partial")
        environment = os.environ | self._settings.libpq_environment()
        with subprocess.Popen(PG_DUMP_COMMAND, stdout=subprocess.PIPE, env=environment) as process, partial_path.open("wb") as target:
            with gzip.GzipFile(filename="", mode="wb", fileobj=target, compresslevel=SEED_COMPRESSION_LEVEL, mtime=SEED_MODIFIED_TIME) as archive:
                shutil.copyfileobj(process.stdout, archive)
        if process.returncode != 0:
            partial_path.unlink(missing_ok=True)
            raise SystemExit(f"pg_dump failed with exit code {process.returncode}")
        partial_path.replace(self._seed_path)
        return self._seed_path.stat().st_size
