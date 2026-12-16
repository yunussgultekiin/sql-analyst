import type { Catalog, CatalogTable, Connection, QueryRun } from "./api";

type CatalogColumn = CatalogTable["columns"][number];
type ForeignKey = CatalogTable["foreign_keys"][number];

export function catalogColumn(changes: Partial<CatalogColumn> = {}): CatalogColumn {
  return { name: "id", data_type: "integer", is_nullable: false, ordinal: 1, ...changes };
}

export function foreignKey(changes: Partial<ForeignKey> = {}): ForeignKey {
  return {
    name: "fk",
    columns: [],
    referenced_schema: "public",
    referenced_table: "item",
    referenced_columns: [],
    ...changes
  };
}

export function catalogTable(changes: Partial<CatalogTable> = {}): CatalogTable {
  return {
    schema_name: "public",
    table_name: "item",
    estimated_row_count: null,
    columns: [],
    primary_key: [],
    unique_constraints: [],
    foreign_keys: [],
    ...changes
  };
}

export function catalog(tables: CatalogTable[]): Catalog {
  return { search_path: ["public"], tables };
}

export function queryRun(changes: Partial<QueryRun> = {}): QueryRun {
  return {
    query_history_id: 1,
    status: "succeeded",
    columns: [],
    rows: [],
    row_count: 0,
    truncated: false,
    duration_ms: 0,
    validations: [],
    plan: null,
    error_message: null,
    error_code: null,
    analysis: null,
    ...changes
  };
}

export function connection(changes: Partial<Connection> = {}): Connection {
  return {
    connection_id: 1,
    name: "Retail",
    database_type: "postgresql",
    host: "retail-db",
    port: 5432,
    database_name: "retail",
    username: "analyst",
    is_read_only: true,
    has_password: true,
    created_at: "2026-01-01T10:00:00Z",
    updated_at: "2026-01-01T10:00:00Z",
    ai_prepared_at: null,
    table_count: null,
    ...changes
  };
}
