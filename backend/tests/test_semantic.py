import pytest
from app.catalog.schemas import Catalog, CatalogColumn, CatalogForeignKey, CatalogTable
from app.semantic.generation import (
    MAX_CARD_COLUMNS,
    detect_sensitive_columns,
    is_sensitive_name,
    normalize_column_name,
    referencing_tables,
    table_grain,
    table_summary
)
from app.semantic.repository import ExistingCard, ExistingSensitiveColumn
from app.semantic.sync import plan_semantic_sync, sampled_columns

SCHEMA = "retail"
EXTRA_COLUMN_COUNT = 5

def column(name: str, data_type: str = "integer", ordinal: int = 1) -> CatalogColumn:
    return CatalogColumn(name=name, data_type=data_type, is_nullable=False, ordinal=ordinal)

def foreign_key(name: str, columns: list[str], table: str, referenced_columns: list[str]) -> CatalogForeignKey:
    return CatalogForeignKey(name=name, columns=columns, referenced_schema=SCHEMA, referenced_table=table, referenced_columns=referenced_columns)

def table(name: str, columns: list[CatalogColumn], primary_key: list[str], foreign_keys: list[CatalogForeignKey] | None = None) -> CatalogTable:
    return CatalogTable(
        schema_name=SCHEMA,
        table_name=name,
        estimated_row_count=None,
        columns=columns,
        primary_key=primary_key,
        unique_constraints=[],
        foreign_keys=foreign_keys or []
    )

CITY = table("city", [column("city_id"), column("name", "text")], ["city_id"])
CUSTOMER = table(
    "customer",
    [column("customer_id"), column("city_id"), column("email", "text"), column("segment", "text"), column("registered_on", "date")],
    ["customer_id"],
    [foreign_key("fk_customer_city", ["city_id"], "city", ["city_id"])]
)
RECEIPT = table(
    "receipt",
    [column("receipt_id"), column("customer_id")],
    ["receipt_id"],
    [foreign_key("fk_receipt_customer", ["customer_id"], "customer", ["customer_id"])]
)
RECEIPT_LINE = table("receipt_line", [column("receipt_id"), column("line_number"), column("quantity")], ["receipt_id", "line_number"])
AUDIT_LOG = table("audit_log", [column("message", "text")], [])
CATALOG = Catalog(search_path=[SCHEMA], tables=[CITY, CUSTOMER, RECEIPT, RECEIPT_LINE, AUDIT_LOG])
SEGMENTS = {(SCHEMA, "customer", "segment"): ["Bireysel", "Kurumsal", "Premium"], (SCHEMA, "customer", "email"): ["a@example.test"]}
EMAIL = (SCHEMA, "customer", "email")

def test_summary_lists_keys_values_and_references() -> None:
    summary = table_summary(CUSTOMER, ["retail.receipt"], SEGMENTS, {EMAIL})
    assert summary == (
        "Table retail.customer. Columns: customer_id (integer, primary key), city_id (integer, references retail.city), "
        "email (text, sensitive), segment (text; values: Bireysel, Kurumsal, Premium), registered_on (date). "
        "Referenced by: retail.receipt."
    )

def test_sensitive_column_never_shows_values() -> None:
    assert "@" not in table_summary(CUSTOMER, [], SEGMENTS, {EMAIL})

def test_summary_without_references_or_values() -> None:
    assert table_summary(AUDIT_LOG, [], {}, set()) == "Table retail.audit_log. Columns: message (text)."

def test_summary_truncates_long_tables() -> None:
    columns = [column(f"c{index}", ordinal=index) for index in range(MAX_CARD_COLUMNS + EXTRA_COLUMN_COUNT)]
    summary = table_summary(table("wide", columns, []), [], {}, set())
    assert f"c{MAX_CARD_COLUMNS - 1} (integer)" in summary
    assert f"c{MAX_CARD_COLUMNS} (integer)" not in summary
    assert summary.endswith(f", and {EXTRA_COLUMN_COUNT} more columns.")

@pytest.mark.parametrize(("catalog_table", "grain"), [
    (CUSTOMER, "One row per customer_id."),
    (RECEIPT_LINE, "One row per receipt_id and line_number."),
    (table("triple", [column("a"), column("b"), column("c")], ["a", "b", "c"]), "One row per a, b and c."),
    (AUDIT_LOG, "No primary key; grain unknown.")
])
def test_grain(catalog_table: CatalogTable, grain: str) -> None:
    assert table_grain(catalog_table) == grain

def test_referencing_tables() -> None:
    assert referencing_tables(CATALOG) == {"retail.city": ["retail.customer"], "retail.customer": ["retail.receipt"]}

@pytest.mark.parametrize(("name", "normalized"), [
    ("CardNumber", "card_number"),
    ("ApiKey", "api_key"),
    ("EMail", "e_mail"),
    ("user-password", "user_password"),
    ("TCKN", "tckn"),
    ("customerTCKN", "customer_tckn"),
    ("APIKey", "api_key")
])
def test_normalize_column_name(name: str, normalized: str) -> None:
    assert normalize_column_name(name) == normalized

@pytest.mark.parametrize("name", [
    "Email",
    "e-mail",
    "EMail",
    "customer_phone",
    "user-password",
    "TCKN",
    "tc_kimlik_no",
    "CardNumber",
    "ApiKey",
    "iban",
    "SSN",
    "gsm_no",
    "CVV",
    "phone_brand",
    "access_token"
])
def test_sensitive_names(name: str) -> None:
    assert is_sensitive_name(name)

@pytest.mark.parametrize("name", ["name", "full_name", "BusinessName", "ClassName", "lessons", "ibanez", "gsmarena", "segment", "brand"])
def test_not_sensitive_names(name: str) -> None:
    assert not is_sensitive_name(name)

def test_detect_sensitive_columns() -> None:
    assert detect_sensitive_columns(CATALOG) == {EMAIL}

def test_plan_generates_cards_except_manual_ones() -> None:
    cards = [ExistingCard(1, SCHEMA, "city", "manual")]
    plan = plan_semantic_sync(CATALOG, cards, [], SEGMENTS)
    assert [card.table_name for card in plan.cards] == ["customer", "receipt", "receipt_line", "audit_log"]
    assert plan.detected_columns == [EMAIL]
    assert "email (text, sensitive)" in plan.cards[0].summary

def test_plan_removes_only_stale_generated_rows() -> None:
    cards = [
        ExistingCard(1, SCHEMA, "dropped", "generated"),
        ExistingCard(2, SCHEMA, "legacy", "manual"),
        ExistingCard(3, SCHEMA, "customer", "generated")
    ]
    sensitive = [
        ExistingSensitiveColumn(10, SCHEMA, "customer", "email", "detected"),
        ExistingSensitiveColumn(11, SCHEMA, "customer", "segment", "detected"),
        ExistingSensitiveColumn(12, SCHEMA, "legacy", "secret_note", "manual")
    ]
    plan = plan_semantic_sync(CATALOG, cards, sensitive, {})
    assert plan.removed_card_ids == [1]
    assert plan.removed_sensitive_ids == [11]
    assert plan.detected_columns == []

def test_manually_flagged_columns_are_protected() -> None:
    sensitive = [ExistingSensitiveColumn(10, SCHEMA, "customer", "segment", "manual")]
    plan = plan_semantic_sync(CATALOG, [], sensitive, SEGMENTS)
    customer_card = next(card for card in plan.cards if card.table_name == "customer")
    assert "segment (text, sensitive)" in customer_card.summary
    assert "Bireysel" not in customer_card.summary

def test_sampled_columns_skip_sensitive_and_manual_tables() -> None:
    cards = [ExistingCard(1, SCHEMA, "city", "manual")]
    sampled = [(catalog_table.table_name, catalog_column.name) for catalog_table, catalog_column in sampled_columns(CATALOG, cards, [])]
    assert sampled == [("customer", "segment"), ("audit_log", "message")]
