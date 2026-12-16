from dataclasses import dataclass
from psycopg import Connection
from ..adapters.protocol import DatabaseAdapter
from ..adapters.registry import open_adapter
from ..agent.tools import is_text_type, sample_values
from ..catalog.schemas import Catalog, CatalogColumn, CatalogTable, ColumnReference
from ..dependencies import PasswordCipher
from .generation import ColumnValues, GeneratedCard, detect_sensitive_columns, generate_card, qualified_name, referencing_tables
from .repository import ExistingCard, ExistingSensitiveColumn, SemanticRepository

MANUAL_SOURCE = "manual"
GENERATED_SOURCE = "generated"
DETECTED_SOURCE = "detected"

TableKey = tuple[str, str]

@dataclass(frozen=True)
class SemanticSyncPlan:
    cards: list[GeneratedCard]
    removed_card_ids: list[int]
    detected_columns: list[ColumnReference]
    removed_sensitive_ids: list[int]

@dataclass(frozen=True)
class SemanticSyncResult:
    generated_table_cards: int
    detected_sensitive_columns: int

def manual_tables(cards: list[ExistingCard]) -> set[TableKey]:
    return {(card.schema_name, card.table_name) for card in cards if card.source == MANUAL_SOURCE}

def existing_references(sensitive: list[ExistingSensitiveColumn]) -> set[ColumnReference]:
    return {(column.schema_name, column.table_name, column.column_name) for column in sensitive}

def sampled_columns(
    catalog: Catalog,
    cards: list[ExistingCard],
    sensitive: list[ExistingSensitiveColumn]
) -> list[tuple[CatalogTable, CatalogColumn]]:
    skipped_tables = manual_tables(cards)
    protected = existing_references(sensitive) | detect_sensitive_columns(catalog)
    return [
        (table, column)
        for table in catalog.tables
        if (table.schema_name, table.table_name) not in skipped_tables
        for column in table.columns
        if is_text_type(column.data_type) and (table.schema_name, table.table_name, column.name) not in protected
    ]

def plan_semantic_sync(
    catalog: Catalog,
    cards: list[ExistingCard],
    sensitive: list[ExistingSensitiveColumn],
    values: ColumnValues
) -> SemanticSyncPlan:
    skipped_tables = manual_tables(cards)
    detected = detect_sensitive_columns(catalog)
    known = existing_references(sensitive)
    protected = known | detected
    referenced = referencing_tables(catalog)
    catalog_tables = {(table.schema_name, table.table_name) for table in catalog.tables}
    return SemanticSyncPlan(
        cards=[
            generate_card(table, referenced.get(qualified_name(table.schema_name, table.table_name), []), values, protected)
            for table in catalog.tables
            if (table.schema_name, table.table_name) not in skipped_tables
        ],
        removed_card_ids=[
            card.table_card_id
            for card in cards
            if card.source == GENERATED_SOURCE and (card.schema_name, card.table_name) not in catalog_tables
        ],
        detected_columns=sorted(detected - known),
        removed_sensitive_ids=[
            column.sensitive_column_id
            for column in sensitive
            if column.source == DETECTED_SOURCE and (column.schema_name, column.table_name, column.column_name) not in detected
        ]
    )

def collect_values(
    adapter: DatabaseAdapter,
    dialect: str,
    catalog: Catalog,
    cards: list[ExistingCard],
    sensitive: list[ExistingSensitiveColumn]
) -> ColumnValues:
    values: ColumnValues = {}
    for table, column in sampled_columns(catalog, cards, sensitive):
        sampled = sample_values(adapter, table, column, dialect)
        if sampled:
            values[(table.schema_name, table.table_name, column.name)] = sampled
    return values

def apply_plan(repository: SemanticRepository, connection_id: int, plan: SemanticSyncPlan) -> None:
    repository.upsert_generated_cards(connection_id, plan.cards)
    repository.delete_generated_cards(plan.removed_card_ids)
    repository.insert_detected_columns(connection_id, plan.detected_columns)
    repository.delete_detected_columns(plan.removed_sensitive_ids)
    repository.mark_synced(connection_id)

def sync_semantic_layer(connection: Connection, adapter: DatabaseAdapter, dialect: str, connection_id: int) -> SemanticSyncResult:
    repository = SemanticRepository(connection)
    catalog = adapter.read_catalog()
    values = collect_values(adapter, dialect, catalog, repository.list_table_cards(connection_id), repository.list_sensitive_columns(connection_id))
    with connection.transaction():
        repository.lock_connection(connection_id)
        plan = plan_semantic_sync(catalog, repository.list_table_cards(connection_id), repository.list_sensitive_columns(connection_id), values)
        apply_plan(repository, connection_id, plan)
        counts = repository.count(connection_id)
    connection.commit()
    return SemanticSyncResult(generated_table_cards=counts.generated_table_cards, detected_sensitive_columns=counts.detected_sensitive_columns)

def sync_connection(connection: Connection, cipher: PasswordCipher, connection_id: int) -> SemanticSyncResult:
    target = open_adapter(connection, cipher, connection_id)
    return sync_semantic_layer(connection, target.adapter, target.dialect, connection_id)
