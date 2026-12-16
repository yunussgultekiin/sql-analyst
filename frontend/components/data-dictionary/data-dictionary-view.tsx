"use client";

import Link from "next/link";
import { useState } from "react";
import { api, type Catalog, type CatalogTable, type Connection, type SemanticOverview } from "@/lib/api";
import { EMPTY_VALUE, formatCompact, formatNumber } from "@/lib/format";
import { useCatalog } from "@/lib/schema-cache";
import { useLoad } from "@/lib/use-load";
import { searchTables } from "@/lib/catalog";
import { TablePicker } from "@/components/ui/table-picker";
import { useConnections } from "@/components/connections/connection-provider";
import { ConnectionGate } from "@/components/connections/connection-gate";
import { ErrorCard } from "@/components/ui/ui";
import styles from "./data-dictionary-view.module.css";
import ui from "@/components/ui/ui.module.css";

const DETAILS_TITLE_ID = "dictionary-table-title";

function tableId(table: CatalogTable): string {
  return `${table.schema_name}.${table.table_name}`;
}

function protectedColumns(overview: SemanticOverview | null, table: CatalogTable): Set<string> {
  const columns = overview?.sensitive_columns ?? [];
  return new Set(
    columns
      .filter((column) => column.schema_name === table.schema_name && column.table_name === table.table_name)
      .map((column) => column.column_name)
  );
}

function keyLabels(table: CatalogTable, column: string): string[] {
  const primary = table.primary_key.includes(column) ? ["PK"] : [];
  const foreign = table.foreign_keys
    .filter((key) => key.columns.includes(column))
    .map((key) => `FK → ${key.referenced_schema}.${key.referenced_table}`);
  return [...primary, ...foreign];
}

export function DataDictionaryView() {
  const { active } = useConnections();
  return (
    <div className={ui.page}>
      <h1 className={ui.title}>Data Dictionary{active ? ` · ${active.name}` : ""}</h1>
      <ConnectionGate>
        {(connection) => <Dictionary key={connection.connection_id} connection={connection} />}
      </ConnectionGate>
    </div>
  );
}

function Dictionary({ connection }: { connection: Connection }) {
  const connectionId = connection.connection_id;
  const catalog = useCatalog(connection);
  const semantic = useLoad(String(connectionId), () => api.semantic(connectionId));

  if (catalog.error)
    return <ErrorCard error={catalog.error} onRetry={catalog.retry} />;
  if (!catalog.data) return <span className={ui.hint}>Loading tables…</span>;
  if (catalog.data.tables.length === 0) return <div className={ui.note}>This database has no tables to show.</div>;
  return (
    <DictionaryBrowser catalog={catalog.data} overview={semantic.data} isOverviewMissing={semantic.error !== null} />
  );
}

type BrowserProps = { catalog: Catalog; overview: SemanticOverview | null; isOverviewMissing: boolean };

function DictionaryBrowser({ catalog, overview, isOverviewMissing }: BrowserProps) {
  const [search, setSearch] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const visible = searchTables(catalog.tables, search);
  const selected = visible.find((table) => tableId(table) === selectedId) ?? visible[0] ?? null;

  return (
    <div className={styles.browser}>
      <TablePicker
        className={styles.tables}
        searchLabel="Search tables and columns"
        search={search}
        onSearch={setSearch}
        total={catalog.tables.length}
        tables={visible}
        keyOf={tableId}
        isChosen={(table) => table === selected}
        marksChoiceAs="current"
        onChoose={(table) => setSelectedId(tableId(table))}
      >
        {(table) => (
          <>
            <span className={styles.tableName}>{table.table_name}</span>
            {table.estimated_row_count !== null && (
              <span className={ui.hint}>
                {formatCompact(table.estimated_row_count)}
                <span className={ui.visuallyHidden}> rows</span>
              </span>
            )}
          </>
        )}
      </TablePicker>
      {selected ? (
        <TableColumns
          key={tableId(selected)}
          table={selected}
          search={search}
          protectedNames={protectedColumns(overview, selected)}
          isOverviewMissing={isOverviewMissing}
        />
      ) : (
        <div className={ui.note}>No tables or columns match “{search.trim()}”.</div>
      )}
    </div>
  );
}

type ColumnsProps = { table: CatalogTable; search: string; protectedNames: Set<string>; isOverviewMissing: boolean };

function TableColumns({ table, search, protectedNames, isOverviewMissing }: ColumnsProps) {
  const text = search.trim().toLowerCase();
  const rows = table.estimated_row_count;

  return (
    <section className={`${ui.card} ${styles.details}`} aria-labelledby={DETAILS_TITLE_ID}>
      <div className={styles.detailsHead}>
        <div className={styles.detailsTitle}>
          <h2 id={DETAILS_TITLE_ID} className={ui.heading}>{tableId(table)}</h2>
          <span className={ui.hint}>
            {rows === null ? "Row count unknown" : `About ${formatNumber(rows)} rows`} · {table.columns.length} columns
          </span>
        </div>
        <Link className={ui.ghost} href={`/er-diagram?table=${encodeURIComponent(tableId(table))}`}>
          Open in ER Diagram
        </Link>
      </div>
      {isOverviewMissing && <span className={ui.hint}>Protected columns could not be loaded.</span>}
      <div className={ui.tableFrame}>
        <div className={ui.tableScroll}>
          <table className={`${ui.table} ${styles.table}`}>
            <thead>
              <tr>
                <th>Column</th>
                <th>Type</th>
                <th>Nullable</th>
                <th>Key</th>
              </tr>
            </thead>
            <tbody>
              {table.columns.map((column) => (
                <tr
                  key={column.name}
                  className={text && column.name.toLowerCase().includes(text) ? styles.match : undefined}
                >
                  <td>
                    <span className={styles.column}>
                      <span className={ui.mono}>{column.name}</span>
                      {protectedNames.has(column.name) && <span className={`${ui.tag} ${ui.tagWarn}`}>Protected</span>}
                    </span>
                  </td>
                  <td className={`${ui.mono} ${styles.type}`}>{column.data_type}</td>
                  <td>{column.is_nullable ? "Yes" : "No"}</td>
                  <td>{keyLabels(table, column.name).join(", ") || EMPTY_VALUE}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </section>
  );
}
