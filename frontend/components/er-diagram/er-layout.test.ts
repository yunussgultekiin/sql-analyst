import { describe, expect, it } from "vitest";
import type { ErDiagram, ErNode } from "@/lib/api";
import { searchTables } from "@/lib/catalog";
import { edgeSymbol, focusDiagram, relationsOf } from "./er-layout";

function table(name: string, columns: string[]): ErNode {
  return {
    id: `retail.${name}`,
    schema_name: "retail",
    table_name: name,
    is_junction: false,
    columns: columns.map((column) => ({
      name: column,
      data_type: "integer",
      is_nullable: false,
      is_primary_key: column === `${name}_id`,
      is_foreign_key: column !== `${name}_id`
    }))
  };
}

function relation(source: string, target: string) {
  return {
    id: `${source}-${target}`,
    source_table: `retail.${source}`,
    source_columns: [`${target}_id`],
    target_table: `retail.${target}`,
    target_columns: [`${target}_id`],
    source_cardinality: "N",
    target_cardinality: "1",
    label: "1:N"
  };
}

const DIAGRAM: ErDiagram = {
  nodes: [
    table("store", ["store_id", "floor_area_m2"]),
    table("receipt", ["receipt_id", "store_id"]),
    table("receipt_line", ["receipt_line_id", "receipt_id"]),
    table("region", ["region_id"])
  ],
  edges: [relation("receipt", "store"), relation("receipt_line", "receipt")]
};

describe("edgeSymbol", () => {
  it("maps backend cardinalities to crow's foot symbols", () => {
    expect(edgeSymbol("1")).toBe("one");
    expect(edgeSymbol("0..1")).toBe("zero-or-one");
    expect(edgeSymbol("N")).toBe("many");
  });

  it("falls back to one for unknown values", () => {
    expect(edgeSymbol("?")).toBe("one");
  });
});

describe("searchTables on diagram nodes", () => {
  it("finds tables by table or column name, ignoring case", () => {
    const names = (search: string) => searchTables(DIAGRAM.nodes, search).map((node) => node.table_name);
    expect(names("RECEIPT")).toEqual(["receipt", "receipt_line"]);
    expect(names("floor")).toEqual(["store"]);
    expect(names("nothing")).toEqual([]);
  });
});

describe("relationsOf", () => {
  it("lists references in both directions", () => {
    const relations = relationsOf(DIAGRAM, "retail.receipt");
    expect(relations.map(({ otherTable, isOutgoing }) => [otherTable, isOutgoing])).toEqual([
      ["retail.store", true],
      ["retail.receipt_line", false]
    ]);
    expect(relationsOf(DIAGRAM, "retail.region")).toEqual([]);
  });
});

describe("focusDiagram", () => {
  it("highlights the selected table, its neighbours and their relations", () => {
    const focus = focusDiagram(DIAGRAM, "retail.receipt", "store");
    expect(Object.fromEntries(focus.tables)).toEqual({
      "retail.store": "related",
      "retail.receipt": "selected",
      "retail.receipt_line": "related",
      "retail.region": "dimmed"
    });
    expect([...focus.relations.values()]).toEqual(["highlighted", "highlighted"]);
  });

  it("marks search matches and dims relations that leave them", () => {
    const focus = focusDiagram(DIAGRAM, null, "receipt");
    expect(focus.tables.get("retail.receipt_line")).toBe("match");
    expect(focus.tables.get("retail.store")).toBe("dimmed");
    expect(Object.fromEntries(focus.relations)).toEqual({
      "receipt-store": "dimmed",
      "receipt_line-receipt": "normal"
    });
  });

  it("leaves everything normal without a selection or search", () => {
    const focus = focusDiagram(DIAGRAM, null, "  ");
    expect(focus.tables.size + focus.relations.size).toBe(0);
  });
});
