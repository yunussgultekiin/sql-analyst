import { Handle, Position, type NodeProps } from "@xyflow/react";
import { HEADER_HEIGHT, NODE_WIDTH, ROW_HEIGHT, type TableFlowNode } from "./er-layout";
import styles from "./table-node.module.css";
import ui from "@/components/ui/ui.module.css";

type KeyColumn = { is_primary_key: boolean; is_foreign_key: boolean };

export function KeyTags({ column }: { column: KeyColumn }) {
  return (
    <>
      {column.is_primary_key && <span className={`${ui.tag} ${ui.tagNeutral}`}>PK</span>}
      {column.is_foreign_key && <span className={`${ui.tag} ${ui.tagAccent}`}>FK</span>}
    </>
  );
}

export function TableNode({ data }: NodeProps<TableFlowNode>) {
  const { table, emphasis } = data;
  return (
    <div className={`${styles.node} ${styles[emphasis] ?? ""}`} style={{ width: NODE_WIDTH }}>
      <Handle type="target" position={Position.Left} className={styles.handle} />
      <div className={styles.title} style={{ height: HEADER_HEIGHT }}>{table.table_name}</div>
      {table.columns.map((column) => (
        <div key={column.name} className={styles.column} style={{ height: ROW_HEIGHT }}>
          <span className={styles.name}>{column.name}</span>
          <span className={styles.type} title={column.data_type}>{column.data_type}</span>
          <KeyTags column={column} />
        </div>
      ))}
      <Handle type="source" position={Position.Right} className={styles.handle} />
    </div>
  );
}
