"use client";

import { useState } from "react";
import type { Catalog, CatalogTable } from "@/lib/api";
import { formatCompact } from "@/lib/format";
import type { Loaded } from "@/lib/use-load";
import { searchTables } from "@/lib/catalog";
import { Chevron, ErrorCard } from "@/components/ui/ui";
import styles from "./data-panel.module.css";
import ui from "@/components/ui/ui.module.css";

type InsertName = (name: string, schema?: string) => void;
type Props = { source: Loaded<Catalog>; onInsert: InsertName };

function emptyText(search: string): string {
  return search.trim() ? `No tables match “${search.trim()}”.` : "This database has no tables to show.";
}

export function DataPanel({ source, onInsert }: Props) {
  const { data: catalog, error, retry } = source;
  const [search, setSearch] = useState("");
  const tables = catalog ? searchTables(catalog.tables, search) : [];

  return (
    <section className={`${ui.card} ${styles.panel}`} aria-label="Data">
      <h2 className={ui.heading}>Data</h2>
      {error && <ErrorCard error={error} onRetry={retry} />}
      {!catalog && !error && <span className={ui.hint}>Loading tables…</span>}
      {catalog && (
        <input
          type="search"
          className={ui.input}
          placeholder="Search tables or columns"
          aria-label="Search tables and columns"
          value={search}
          onChange={(event) => setSearch(event.target.value)}
        />
      )}
      {catalog && tables.length === 0 && <span className={ui.hint}>{emptyText(search)}</span>}
      <ul className={ui.plainList}>
        {tables.map((table) => (
          <TableItem key={`${table.schema_name}.${table.table_name}`} table={table} onInsert={onInsert} />
        ))}
      </ul>
    </section>
  );
}

type TableItemProps = { table: CatalogTable; onInsert: InsertName };

function TableItem({ table, onInsert }: TableItemProps) {
  const [isOpen, setIsOpen] = useState(false);
  const { table_name: name, estimated_row_count: rows } = table;

  return (
    <li>
      <div className={styles.row}>
        <button
          className={styles.toggle}
          aria-expanded={isOpen}
          aria-label={`Columns of ${name}`}
          onClick={() => setIsOpen(!isOpen)}
        >
          <Chevron isOpen={isOpen} />
        </button>
        <button className={styles.name} title={`Add ${name}`} onClick={() => onInsert(name, table.schema_name)}>
          {name}
        </button>
        {rows !== null && <span className={ui.hint} title={`About ${rows} rows`}>{formatCompact(rows)}</span>}
      </div>
      {isOpen && (
        <ul className={styles.columns}>
          {table.columns.map((column) => (
            <li key={column.name} className={styles.row}>
              <button className={styles.name} title={`Add ${column.name}`} onClick={() => onInsert(column.name)}>
                {column.name}
              </button>
              <span className={`${ui.hint} ${styles.type}`}>{column.data_type}</span>
            </li>
          ))}
        </ul>
      )}
    </li>
  );
}
