from .schemas import Catalog, CatalogForeignKey, CatalogTable, ErColumn, ErDiagram, ErEdge, ErNode

EXACTLY_ONE = "1"
ZERO_OR_ONE = "0..1"
MANY = "N"
MANY_TO_MANY_LABEL = "N:M"
JUNCTION_FOREIGN_KEY_COUNT = 2
TABLE_ID = "{schema}.{table}"
FOREIGN_KEY_EDGE_ID = "{table_id}.{key_name}"
MANY_TO_MANY_EDGE_ID = "{table_id}.many_to_many"

def table_id(table: CatalogTable) -> str:
    return TABLE_ID.format(schema=table.schema_name, table=table.table_name)

def referenced_table_id(foreign_key: CatalogForeignKey) -> str:
    return TABLE_ID.format(schema=foreign_key.referenced_schema, table=foreign_key.referenced_table)

def is_junction(table: CatalogTable, foreign_keys: list[CatalogForeignKey]) -> bool:
    if len(foreign_keys) != JUNCTION_FOREIGN_KEY_COUNT or not table.primary_key:
        return False
    return {column for key in foreign_keys for column in key.columns} == set(table.primary_key)

def source_cardinality(table: CatalogTable, foreign_key: CatalogForeignKey) -> str:
    unique_column_sets = [set(table.primary_key), *(set(columns) for columns in table.unique_constraints)]
    return ZERO_OR_ONE if set(foreign_key.columns) in unique_column_sets else MANY

def target_cardinality(table: CatalogTable, foreign_key: CatalogForeignKey) -> str:
    nullable_columns = {column.name for column in table.columns if column.is_nullable}
    return ZERO_OR_ONE if nullable_columns.intersection(foreign_key.columns) else EXACTLY_ONE

def foreign_key_edge(table: CatalogTable, foreign_key: CatalogForeignKey) -> ErEdge:
    source = source_cardinality(table, foreign_key)
    target = target_cardinality(table, foreign_key)
    return ErEdge(
        id=FOREIGN_KEY_EDGE_ID.format(table_id=table_id(table), key_name=foreign_key.name),
        source_table=table_id(table),
        source_columns=foreign_key.columns,
        target_table=referenced_table_id(foreign_key),
        target_columns=foreign_key.referenced_columns,
        source_cardinality=source,
        target_cardinality=target,
        label=f"{target}:{source}"
    )

def many_to_many_edge(table: CatalogTable, foreign_keys: list[CatalogForeignKey]) -> ErEdge:
    first, second = sorted(foreign_keys, key=referenced_table_id)
    return ErEdge(
        id=MANY_TO_MANY_EDGE_ID.format(table_id=table_id(table)),
        source_table=referenced_table_id(first),
        source_columns=first.referenced_columns,
        target_table=referenced_table_id(second),
        target_columns=second.referenced_columns,
        source_cardinality=MANY,
        target_cardinality=MANY,
        label=MANY_TO_MANY_LABEL
    )

def er_node(table: CatalogTable, junction: bool) -> ErNode:
    foreign_key_columns = {column for key in table.foreign_keys for column in key.columns}
    return ErNode(
        id=table_id(table),
        schema_name=table.schema_name,
        table_name=table.table_name,
        is_junction=junction,
        columns=[
            ErColumn(
                name=column.name,
                data_type=column.data_type,
                is_nullable=column.is_nullable,
                is_primary_key=column.name in table.primary_key,
                is_foreign_key=column.name in foreign_key_columns
            )
            for column in table.columns
        ]
    )

def build_er_diagram(catalog: Catalog) -> ErDiagram:
    known_tables = {table_id(table) for table in catalog.tables}
    nodes: list[ErNode] = []
    edges: list[ErEdge] = []
    for table in catalog.tables:
        foreign_keys = [key for key in table.foreign_keys if referenced_table_id(key) in known_tables]
        junction = is_junction(table, foreign_keys)
        nodes.append(er_node(table, junction))
        edges.extend(foreign_key_edge(table, key) for key in foreign_keys)
        if junction:
            edges.append(many_to_many_edge(table, foreign_keys))
    return ErDiagram(nodes=nodes, edges=edges)
