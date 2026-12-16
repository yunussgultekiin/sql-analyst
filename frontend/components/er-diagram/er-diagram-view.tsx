"use client";

import "@xyflow/react/dist/style.css";
import { Background, Controls, ReactFlow, ReactFlowProvider, useReactFlow, NodeChangeset } from "@xyflow/react";
import { useSearchParams } from "next/navigation";
import { useState, type KeyboardEvent } from "react";
import type { Connection, ErDiagram } from "@/lib/api";
import { forgetSchema, loadDiagram, schemaKey } from "@/lib/schema-cache";
import { searchTables } from "@/lib/catalog";
import { TablePicker } from "@/components/ui/table-picker";
import { focusDiagram, layoutDiagram, relationsOf, type RelationFlowEdge, type TableFlowNode } from "./er-layout";
import { useLoad } from "@/lib/use-load";
import { useConnections } from "@/components/connections/connection-provider";
import { ConnectionGate } from "@/components/connections/connection-gate";
import { EdgeMarkers, RelationEdge } from "./relation-edge";
import { TableDetails } from "./table-details";
import { TableNode } from "./table-node";
import { ErrorCard } from "@/components/ui/ui";
import styles from "./er-diagram-view.module.css";
import ui from "@/components/ui/ui.module.css";

const NODE_TYPES = { table: TableNode };
const EDGE_TYPES = { relation: RelationEdge };
const FOCUS_ANIMATION_MS = 300;
const FOCUS_MAX_ZOOM = 1;
const MIN_ZOOM = 0.1;
const GRID_GAP = 20;
const EDGE_LAYER = 0;
const HIGHLIGHTED_EDGE_LAYER = 1;

type LoadedDiagram = { diagram: ErDiagram; nodes: TableFlowNode[]; edges: RelationFlowEdge[] };

export function ErDiagramView() {
  const { active } = useConnections();
  const [refreshCount, setRefreshCount] = useState(0);

  function refresh() {
    if (active) forgetSchema(active.connection_id);
    setRefreshCount((count) => count + 1);
  }

  return (
    <div className={ui.page}>
      <div className={styles.header}>
        <h1 className={ui.title}>ER Diagram{active ? ` · ${active.name}` : ""}</h1>
        <button className={ui.ghost} disabled={active === null} onClick={refresh}>Refresh</button>
      </div>
      <ConnectionGate>
        {(connection) => <DiagramLoader key={`${connection.connection_id}-${refreshCount}`} connection={connection} />}
      </ConnectionGate>
    </div>
  );
}

async function loadLayout(connection: Connection): Promise<LoadedDiagram> {
  const diagram = await loadDiagram(connection);
  return { diagram, ...(await layoutDiagram(diagram)) };
}

function DiagramLoader({ connection }: { connection: Connection }) {
  const initialTable = useSearchParams().get("table");
  const { data: loaded, error, retry } = useLoad(schemaKey(connection), () => loadLayout(connection));

  function reloadDiagram() {
    forgetSchema(connection.connection_id);
    retry();
  }

  if (error) return <ErrorCard error={error} onRetry={reloadDiagram} />;
  if (!loaded) return <span className={ui.hint}>Loading diagram…</span>;
  if (loaded.diagram.nodes.length === 0) return <div className={ui.note}>This database has no tables to show.</div>;
  return <ReactFlowProvider><DiagramExplorer loaded={loaded} initialTable={initialTable} /></ReactFlowProvider>;
}

type ExplorerProps = { loaded: LoadedDiagram; initialTable: string | null };

function DiagramExplorer({ loaded, initialTable }: ExplorerProps) {
  const { diagram, edges } = loaded;
  const [nodes, setNodes] = useState(loaded.nodes);
  const [selectedId, setSelectedId] = useState(() =>
    diagram.nodes.some((node) => node.id === initialTable) ? initialTable : null
  );
  const [initialFocus] = useState(() => selectedId && neighbourhood(selectedId));
  const [search, setSearch] = useState("");
  const { fitView } = useReactFlow();
  const focus = focusDiagram(diagram, selectedId, search);
  const visibleTables = searchTables(diagram.nodes, search);
  const selected = diagram.nodes.find((node) => node.id === selectedId) ?? null;

  const flowNodes: TableFlowNode[] = nodes.map((node) => ({
    ...node,
    selected: node.id === selectedId,
    data: { ...node.data, emphasis: focus.tables.get(node.id) ?? "normal" }
  }));
  const flowEdges: RelationFlowEdge[] = edges.map((edge) => {
    const emphasis = focus.relations.get(edge.id) ?? "normal";
    return {
      ...edge,
      zIndex: emphasis === "highlighted" ? HIGHLIGHTED_EDGE_LAYER : EDGE_LAYER,
      data: edge.data && { ...edge.data, emphasis }
    };
  });

  function neighbourhood(id: string): string[] {
    return [id, ...relationsOf(diagram, id).map((relation) => relation.otherTable)];
  }

  function show(ids: string[]) {
    if (ids.length === 0) return;
    void fitView({ nodes: ids.map((id) => ({ id })), duration: FOCUS_ANIMATION_MS, maxZoom: FOCUS_MAX_ZOOM });
  }

  function select(id: string | null) {
    setSelectedId(id);
    if (id !== null) show(neighbourhood(id));
  }

  function changeSearch(text: string) {
    setSearch(text);
    setSelectedId(null);
    if (text.trim()) show(searchTables(diagram.nodes, text).map((node) => node.id));
  }

  function changeNodes(changes: NodeChangeset<TableFlowNode>) {
    const selections = changes.getByType("select");
    if (selections.length > 0) setSelectedId(selections.find((change) => change.selected)?.id ?? null);
    const moves = changes.toArray().filter((change) => change.type !== "select");
    setNodes((current) => new NodeChangeset(moves).applyTo(current));
  }

  function clearOnEscape(event: KeyboardEvent) {
    if (event.key === "Escape") setSelectedId(null);
  }

  return (
    <div className={`${styles.explorer} ${selected ? styles.withDetails : ""}`} onKeyDown={clearOnEscape}>
      <TablePicker
        className={styles.tables}
        searchLabel="Search tables and columns"
        search={search}
        onSearch={changeSearch}
        total={diagram.nodes.length}
        tables={visibleTables}
        keyOf={(table) => table.id}
        isChosen={(table) => table.id === selectedId}
        marksChoiceAs="pressed"
        onChoose={(table) => select(table.id === selectedId ? null : table.id)}
      >
        {(table) => (
          <>
            <span>{table.table_name}</span>
            <span className={ui.hint} aria-hidden="true">{table.columns.length}</span>
          </>
        )}
      </TablePicker>
      <div className={styles.canvas} role="region" aria-label="Diagram">
        <EdgeMarkers />
        <ReactFlow
          nodes={flowNodes}
          edges={flowEdges}
          nodeTypes={NODE_TYPES}
          edgeTypes={EDGE_TYPES}
          onNodesChange={changeNodes}
          onPaneClick={() => setSelectedId(null)}
          forceColorMode="light"
          fitView
          fitViewOptions={
            initialFocus
              ? { nodes: initialFocus.map((id) => ({ id })), maxZoom: FOCUS_MAX_ZOOM }
              : undefined
          }
          nodesConnectable={false}
          edgesFocusable={false}
          minZoom={MIN_ZOOM}
        >
          <Background color="var(--line)" gap={GRID_GAP} />
          <Controls showInteractive={false} />
        </ReactFlow>
      </div>
      {selected && <TableDetails diagram={diagram} table={selected} onSelect={select} />}
    </div>
  );
}
