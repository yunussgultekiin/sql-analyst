type SearchableTable = { table_name: string; columns: { name: string }[] };

export function searchTables<T extends SearchableTable>(tables: T[], search: string): T[] {
  const text = search.trim().toLowerCase();
  return tables.filter((table) =>
    [table.table_name, ...table.columns.map((column) => column.name)].some((name) => name.toLowerCase().includes(text))
  );
}
