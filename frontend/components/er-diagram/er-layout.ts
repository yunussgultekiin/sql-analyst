import ELK from "elkjs/lib/elk.bundled.js";
import type { Edge, Node } from "@xyflow/react";
import type { ErDiagram, ErEdge, ErNode } from "@/lib/api";
import { searchTables } from "@/lib/catalog";

export const NODE_WIDTH = 220;
export const HEADER_HEIGHT = 34;
export const ROW_HEIGHT = 26;
const NODE_SPACING = "60";
const LAYER_SPACING = "90";

const SYMBOL_BY_CARDINALITY: Record<string, EdgeSymbol> = { "1": "one", "0..1": "zero-or-one", N: "many" };

export type EdgeSymbol = "one" | "zero-or-one" | "many";
type TableEmphasis = "selected" | "related" | "match" | "dimmed" | "normal";
type RelationEmphasis = "highlighted" | "dimmed" | "normal";

type TableNodeData = { table: ErNode; emphasis: TableEmphasis };
type RelationEdgeData = { relation: ErEdge; emphasis: RelationEmphasis };
export type TableFlowNode = Node<TableNodeData>;
export type RelationFlowEdge = Edge<RelationEdgeData>;

type DiagramFocus = { tables: Map<string, TableEmphasis>; relations: Map<string, RelationEmphasis> };

type Relation = { edge: ErEdge; otherTable: string; isOutgoing: boolean };

export function edgeSymbol(cardinality: string): EdgeSymbol {
  return SYMBOL_BY_CARDINALITY[cardinality] ?? "one";
}

export function relationsOf(diagram: ErDiagram, tableId: string): Relation[] {
  return diagram.edges.flatMap((edge): Relation[] => {
    if (edge.source_table === tableId) return [{ edge, otherTable: edge.target_table, isOutgoing: true }];
    if (edge.target_table === tableId) return [{ edge, otherTable: edge.source_table, isOutgoing: false }];
    return [];
  });
}

function selectionFocus(diagram: ErDiagram, selectedId: string): DiagramFocus {
  const relations = relationsOf(diagram, selectedId);
  const related = new Set(relations.map((relation) => relation.otherTable));
  const highlighted = new Set(relations.map((relation) => relation.edge.id));
  return {
    tables: new Map(
      diagram.nodes.map(({ id }) => [id, id === selectedId ? "selected" : related.has(id) ? "related" : "dimmed"])
    ),
    relations: new Map(diagram.edges.map(({ id }) => [id, highlighted.has(id) ? "highlighted" : "dimmed"]))
  };
}

function searchFocus(diagram: ErDiagram, search: string): DiagramFocus {
  const matches = new Set(searchTables(diagram.nodes, search).map(({ id }) => id));
  return {
    tables: new Map(diagram.nodes.map(({ id }) => [id, matches.has(id) ? "match" : "dimmed"])),
    relations: new Map(
      diagram.edges.map((edge) => [
        edge.id,
        matches.has(edge.source_table) && matches.has(edge.target_table) ? "normal" : "dimmed"
      ])
    )
  };
}

export function focusDiagram(diagram: ErDiagram, selectedId: string | null, search: string): DiagramFocus {
  if (selectedId !== null) return selectionFocus(diagram, selectedId);
  if (search.trim() !== "") return searchFocus(diagram, search);
  return { tables: new Map(), relations: new Map() };
}

function nodeHeight(columnCount: number): number {
  return HEADER_HEIGHT + columnCount * ROW_HEIGHT;
}

export async function layoutDiagram(
  diagram: ErDiagram
): Promise<{ nodes: TableFlowNode[]; edges: RelationFlowEdge[] }> {
  const layout = await new ELK().layout({
    id: "root",
    layoutOptions: {
      "elk.algorithm": "layered",
      "elk.direction": "RIGHT",
      "elk.spacing.nodeNode": NODE_SPACING,
      "elk.layered.spacing.nodeNodeBetweenLayers": LAYER_SPACING
    },
    children: diagram.nodes.map((node) => ({
      id: node.id,
      width: NODE_WIDTH,
      height: nodeHeight(node.columns.length)
    })),
    edges: diagram.edges.map((edge) => ({ id: edge.id, sources: [edge.source_table], targets: [edge.target_table] }))
  });
  const positions = new Map((layout.children ?? []).map((child) => [child.id, { x: child.x ?? 0, y: child.y ?? 0 }]));
  const nodes = diagram.nodes.map((table) => ({
    id: table.id,
    type: "table",
    ariaLabel: `Table ${table.table_name}`,
    position: positions.get(table.id) ?? { x: 0, y: 0 },
    data: { table, emphasis: "normal" as const }
  }));
  const edges = diagram.edges.map((relation) => ({
    id: relation.id,
    type: "relation",
    source: relation.source_table,
    target: relation.target_table,
    data: { relation, emphasis: "normal" as const }
  }));
  return { nodes, edges };
}
