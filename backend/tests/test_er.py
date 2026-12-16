from app.catalog.er_diagram import build_er_diagram
from app.catalog.schemas import Catalog, CatalogColumn, CatalogForeignKey, CatalogTable, ErDiagram, ErEdge

SCHEMA_NAME = "shop"
INTEGER = "integer"

def column(name: str, ordinal: int, is_nullable: bool = False) -> CatalogColumn:
    return CatalogColumn(name=name, data_type=INTEGER, is_nullable=is_nullable, ordinal=ordinal)

def foreign_key(name: str, columns: list[str], referenced_table: str, referenced_columns: list[str]) -> CatalogForeignKey:
    return CatalogForeignKey(
        name=name,
        columns=columns,
        referenced_schema=SCHEMA_NAME,
        referenced_table=referenced_table,
        referenced_columns=referenced_columns
    )

def table(
    name: str,
    columns: list[CatalogColumn],
    primary_key: list[str],
    foreign_keys: list[CatalogForeignKey] | None = None,
    unique_constraints: list[list[str]] | None = None
) -> CatalogTable:
    return CatalogTable(
        schema_name=SCHEMA_NAME,
        table_name=name,
        estimated_row_count=None,
        columns=columns,
        primary_key=primary_key,
        unique_constraints=unique_constraints or [],
        foreign_keys=foreign_keys or []
    )

def parent(name: str) -> CatalogTable:
    return table(name, [column("id", 1)], ["id"])

def customer_foreign_key() -> CatalogForeignKey:
    return foreign_key("fk_customer", ["customer_id"], "customer", ["id"])

def only_edge(diagram: ErDiagram) -> ErEdge:
    assert len(diagram.edges) == 1
    return diagram.edges[0]

def test_non_unique_not_null_foreign_key_is_one_to_many() -> None:
    child = table("orders", [column("id", 1), column("customer_id", 2)], ["id"], [customer_foreign_key()])
    edge = only_edge(build_er_diagram(Catalog(search_path=[SCHEMA_NAME], tables=[parent("customer"), child])))
    assert edge.source_table == "shop.orders"
    assert edge.target_table == "shop.customer"
    assert edge.source_columns == ["customer_id"]
    assert edge.target_columns == ["id"]
    assert (edge.target_cardinality, edge.source_cardinality, edge.label) == ("1", "N", "1:N")

def test_foreign_key_equal_to_primary_key_is_one_to_zero_or_one() -> None:
    child = table("customer_profile", [column("customer_id", 1)], ["customer_id"], [customer_foreign_key()])
    edge = only_edge(build_er_diagram(Catalog(search_path=[SCHEMA_NAME], tables=[parent("customer"), child])))
    assert edge.label == "1:0..1"

def test_unique_foreign_key_is_one_to_zero_or_one() -> None:
    child = table(
        "passport",
        [column("id", 1), column("person_id", 2)],
        ["id"],
        [foreign_key("fk_person", ["person_id"], "person", ["id"])],
        [["person_id"]]
    )
    edge = only_edge(build_er_diagram(Catalog(search_path=[SCHEMA_NAME], tables=[parent("person"), child])))
    assert edge.label == "1:0..1"

def test_nullable_foreign_key_is_zero_or_one_to_many() -> None:
    child = table("receipt", [column("id", 1), column("customer_id", 2, is_nullable=True)], ["id"], [customer_foreign_key()])
    edge = only_edge(build_er_diagram(Catalog(search_path=[SCHEMA_NAME], tables=[parent("customer"), child])))
    assert (edge.target_cardinality, edge.source_cardinality, edge.label) == ("0..1", "N", "0..1:N")

def test_multi_column_foreign_key_keeps_column_order() -> None:
    receipt_line = table("receipt_line", [column("receipt_id", 1), column("line_number", 2)], ["receipt_id", "line_number"])
    line_return = table(
        "line_return",
        [column("id", 1), column("receipt_id", 2), column("line_number", 3)],
        ["id"],
        [foreign_key("fk_line", ["receipt_id", "line_number"], "receipt_line", ["receipt_id", "line_number"])]
    )
    edge = only_edge(build_er_diagram(Catalog(search_path=[SCHEMA_NAME], tables=[receipt_line, line_return])))
    assert edge.source_columns == ["receipt_id", "line_number"]
    assert edge.target_columns == ["receipt_id", "line_number"]
    assert edge.label == "1:N"

def test_junction_table_adds_many_to_many_edge() -> None:
    book_tag = table(
        "book_tag",
        [column("book_id", 1), column("tag_id", 2)],
        ["book_id", "tag_id"],
        [foreign_key("fk_book", ["book_id"], "book", ["id"]), foreign_key("fk_tag", ["tag_id"], "tag", ["id"])]
    )
    diagram = build_er_diagram(Catalog(search_path=[SCHEMA_NAME], tables=[parent("book"), book_tag, parent("tag")]))
    junctions = {node.id: node.is_junction for node in diagram.nodes}
    assert junctions == {"shop.book": False, "shop.book_tag": True, "shop.tag": False}
    labels = {(edge.source_table, edge.target_table): edge.label for edge in diagram.edges}
    assert labels == {("shop.book_tag", "shop.book"): "1:N", ("shop.book_tag", "shop.tag"): "1:N", ("shop.book", "shop.tag"): "N:M"}
    many_to_many = next(edge for edge in diagram.edges if edge.label == "N:M")
    assert (many_to_many.source_cardinality, many_to_many.target_cardinality) == ("N", "N")

def test_self_reference_foreign_key() -> None:
    employee = table(
        "employee",
        [column("id", 1), column("manager_id", 2, is_nullable=True)],
        ["id"],
        [foreign_key("fk_manager", ["manager_id"], "employee", ["id"])]
    )
    diagram = build_er_diagram(Catalog(search_path=[SCHEMA_NAME], tables=[employee]))
    edge = only_edge(diagram)
    assert edge.source_table == edge.target_table == "shop.employee"
    assert edge.label == "0..1:N"
    columns = {node_column.name: node_column.is_foreign_key for node_column in diagram.nodes[0].columns}
    assert columns == {"id": False, "manager_id": True}
