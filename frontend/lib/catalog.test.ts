import { expect, it } from "vitest";
import { searchTables } from "./catalog";
import { catalogColumn, catalogTable } from "./test-fixtures";

it("searches tables by table and column name", () => {
  const table = (name: string, column: string) =>
    catalogTable({ table_name: name, columns: [catalogColumn({ name: column })] });
  const tables = [table("store", "city_id"), table("receipt", "issued_at")];
  const names = (search: string) => searchTables(tables, search).map((found) => found.table_name);
  expect(names("")).toEqual(["store", "receipt"]);
  expect(names(" STORE")).toEqual(["store"]);
  expect(names("issued")).toEqual(["receipt"]);
});
