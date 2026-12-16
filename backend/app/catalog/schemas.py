from pydantic import BaseModel

ColumnReference = tuple[str, str, str]

class CatalogColumn(BaseModel):
    name: str
    data_type: str
    is_nullable: bool
    ordinal: int

class CatalogForeignKey(BaseModel):
    name: str
    columns: list[str]
    referenced_schema: str
    referenced_table: str
    referenced_columns: list[str]

class CatalogTable(BaseModel):
    schema_name: str
    table_name: str
    estimated_row_count: int | None
    columns: list[CatalogColumn]
    primary_key: list[str]
    unique_constraints: list[list[str]]
    foreign_keys: list[CatalogForeignKey]

class Catalog(BaseModel):
    search_path: list[str]
    tables: list[CatalogTable]

class ErColumn(BaseModel):
    name: str
    data_type: str
    is_nullable: bool
    is_primary_key: bool
    is_foreign_key: bool

class ErNode(BaseModel):
    id: str
    schema_name: str
    table_name: str
    is_junction: bool
    columns: list[ErColumn]

class ErEdge(BaseModel):
    id: str
    source_table: str
    source_columns: list[str]
    target_table: str
    target_columns: list[str]
    source_cardinality: str
    target_cardinality: str
    label: str

class ErDiagram(BaseModel):
    nodes: list[ErNode]
    edges: list[ErEdge]
