import sqlite3
from pathlib import Path
import pytest
from app.adapters.protocol import ConnectionTarget, TargetDatabaseError
from app.adapters.sqlite import SqliteAdapter
from app.catalog.er_diagram import build_er_diagram
from app.queries.validator import check_references, check_statement

SCHEMA = """
    CREATE TABLE author (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE);
    CREATE TABLE book (
        id INTEGER PRIMARY KEY,
        author_id INTEGER NOT NULL REFERENCES author (id),
        editor_id INTEGER REFERENCES author,
        title TEXT NOT NULL
    );
    CREATE TABLE tag (id INTEGER PRIMARY KEY, label TEXT NOT NULL);
    CREATE TABLE book_tag (
        book_id INTEGER NOT NULL REFERENCES book (id),
        tag_id INTEGER NOT NULL REFERENCES tag (id),
        PRIMARY KEY (book_id, tag_id)
    );
    INSERT INTO author (id, name) VALUES (1, 'Sabahattin Ali');
"""

def sqlite_target(path: Path) -> ConnectionTarget:
    return ConnectionTarget(database_type="sqlite", host=None, port=None, database_name=str(path), username=None, password=None)

@pytest.fixture
def adapter(tmp_path: Path) -> SqliteAdapter:
    path = tmp_path / "library.db"
    with sqlite3.connect(path) as connection:
        connection.executescript(SCHEMA)
    connection.close()
    return SqliteAdapter(sqlite_target(path))

def test_returns_sqlite_version(adapter: SqliteAdapter) -> None:
    assert adapter.test() == sqlite3.sqlite_version

def test_reads_catalog(adapter: SqliteAdapter) -> None:
    catalog = adapter.read_catalog()
    assert catalog.search_path == ["main"]
    tables = {table.table_name: table for table in catalog.tables}
    assert list(tables) == ["author", "book", "book_tag", "tag"]
    assert {table.schema_name for table in tables.values()} == {"main"}
    assert {table.estimated_row_count for table in tables.values()} == {None}
    book = tables["book"]
    assert [(c.name, c.data_type, c.is_nullable, c.ordinal) for c in book.columns] == [
        ("id", "INTEGER", True, 1),
        ("author_id", "INTEGER", False, 2),
        ("editor_id", "INTEGER", True, 3),
        ("title", "TEXT", False, 4)
    ]
    assert book.primary_key == ["id"]
    assert sorted((key.columns, key.referenced_table, key.referenced_columns) for key in book.foreign_keys) == [
        (["author_id"], "author", ["id"]),
        (["editor_id"], "author", ["id"])
    ]
    assert tables["author"].unique_constraints == [["name"]]
    assert tables["book_tag"].primary_key == ["book_id", "tag_id"]
    assert tables["book_tag"].unique_constraints == []

def test_builds_er_labels(adapter: SqliteAdapter) -> None:
    diagram = build_er_diagram(adapter.read_catalog())
    foreign_key_edges = [edge for edge in diagram.edges if edge.label != "N:M"]
    labels = sorted((edge.source_table, edge.source_columns, edge.target_table, edge.label) for edge in foreign_key_edges)
    assert labels == [
        ("main.book", ["author_id"], "main.author", "1:N"),
        ("main.book", ["editor_id"], "main.author", "0..1:N"),
        ("main.book_tag", ["book_id"], "main.book", "1:N"),
        ("main.book_tag", ["tag_id"], "main.tag", "1:N")
    ]
    many_to_many = next(edge for edge in diagram.edges if edge.label == "N:M")
    assert (many_to_many.source_table, many_to_many.source_columns) == ("main.book", ["id"])
    assert (many_to_many.target_table, many_to_many.target_columns) == ("main.tag", ["id"])
    assert [node.table_name for node in diagram.nodes if node.is_junction] == ["book_tag"]

@pytest.mark.parametrize("statement", ["INSERT INTO author (id, name) VALUES (2, 'Orhan Kemal')", "CREATE TABLE intruder (id INTEGER)"])
def test_connection_rejects_writes(adapter: SqliteAdapter, statement: str) -> None:
    with pytest.raises(TargetDatabaseError), adapter.connect() as connection:
        connection.execute(statement)

def test_missing_file_raises_target_error(tmp_path: Path) -> None:
    missing = tmp_path / "missing.db"
    with pytest.raises(TargetDatabaseError) as raised:
        SqliteAdapter(sqlite_target(missing)).test()
    assert raised.value.code == "database_not_found"
    assert not missing.exists()

@pytest.mark.parametrize(("sql", "code"), [("SELECT missing FROM author", "unknown_object"), ("SELEC 1", "syntax_error")])
def test_query_error_codes(adapter: SqliteAdapter, sql: str, code: str) -> None:
    with pytest.raises(TargetDatabaseError) as raised:
        adapter.execute(sql, 1)
    assert raised.value.code == code

def test_execute_returns_rows_without_types(adapter: SqliteAdapter) -> None:
    result = adapter.execute("SELECT id, name FROM author", 10)
    assert [(column.name, column.data_type) for column in result.columns] == [("id", None), ("name", None)]
    assert result.rows == [(1, "Sabahattin Ali")]
    assert result.truncated is False

def test_execute_truncates_to_max_rows(adapter: SqliteAdapter) -> None:
    numbers = "WITH RECURSIVE n (value) AS (SELECT 1 UNION ALL SELECT value + 1 FROM n WHERE value < 5) SELECT value FROM n"
    result = adapter.execute(numbers, 2)
    assert result.rows == [(1,), (2,)]
    assert result.truncated is True

def test_explain_returns_query_plan(adapter: SqliteAdapter) -> None:
    assert "author" in adapter.explain("SELECT * FROM book JOIN author ON author.id = book.author_id")

def test_unqualified_table_passes_validation(adapter: SqliteAdapter) -> None:
    stage = check_statement("SELECT title FROM book", "sqlite")
    assert check_references(stage.statement, "sqlite", adapter.read_catalog(), set(), "manual").passed
