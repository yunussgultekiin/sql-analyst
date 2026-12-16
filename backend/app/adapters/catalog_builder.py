from collections import defaultdict
from collections.abc import Hashable
from typing import Any
from ..catalog.schemas import Catalog, CatalogColumn, CatalogForeignKey, CatalogTable

PRIMARY_KEY = "PRIMARY KEY"
TABLE_KEY = "table_key"
CONSTRAINT_NAME = "constraint_name"

Row = dict[str, Any]

def group_rows(rows: list[Row], key: str) -> defaultdict[Hashable, list[Row]]:
    grouped: defaultdict[Hashable, list[Row]] = defaultdict(list)
    for row in rows:
        grouped[row[key]].append(row)
    return grouped

def build_foreign_key(name: str, rows: list[Row]) -> CatalogForeignKey:
    return CatalogForeignKey(
        name=name,
        columns=[row["column_name"] for row in rows],
        referenced_schema=rows[0]["referenced_schema"],
        referenced_table=rows[0]["referenced_table"],
        referenced_columns=[row["referenced_column"] for row in rows]
    )

def build_table(table: Row, columns: list[Row], key_columns: list[Row], foreign_key_columns: list[Row]) -> CatalogTable:
    keys = group_rows(key_columns, CONSTRAINT_NAME)
    primary_key = next(([row["column_name"] for row in rows] for rows in keys.values() if rows[0]["constraint_type"] == PRIMARY_KEY), [])
    unique_column_sets = dict.fromkeys(
        tuple(row["column_name"] for row in rows) for rows in keys.values() if rows[0]["constraint_type"] != PRIMARY_KEY
    )
    return CatalogTable(
        schema_name=table["schema_name"],
        table_name=table["table_name"],
        estimated_row_count=table["estimated_row_count"],
        columns=[
            CatalogColumn(name=row["name"], data_type=row["data_type"], is_nullable=bool(row["is_nullable"]), ordinal=row["ordinal"])
            for row in columns
        ],
        primary_key=primary_key,
        unique_constraints=[list(column_set) for column_set in unique_column_sets],
        foreign_keys=[build_foreign_key(name, rows) for name, rows in group_rows(foreign_key_columns, CONSTRAINT_NAME).items()]
    )

def build_catalog(search_path: list[str], tables: list[Row], columns: list[Row], key_columns: list[Row], foreign_key_columns: list[Row]) -> Catalog:
    grouped_columns = group_rows(columns, TABLE_KEY)
    grouped_keys = group_rows(key_columns, TABLE_KEY)
    grouped_foreign_keys = group_rows(foreign_key_columns, TABLE_KEY)
    return Catalog(search_path=search_path, tables=[
        build_table(table, grouped_columns[table[TABLE_KEY]], grouped_keys[table[TABLE_KEY]], grouped_foreign_keys[table[TABLE_KEY]])
        for table in tables
    ])
