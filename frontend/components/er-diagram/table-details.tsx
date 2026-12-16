import type { ErDiagram, ErEdge, ErNode } from "@/lib/api";
import { relationsOf } from "./er-layout";
import { KeyTags } from "./table-node";
import styles from "./table-details.module.css";
import ui from "@/components/ui/ui.module.css";

function relationText(edge: ErEdge, names: Map<string, string>): string {
  if (edge.source_columns.length === 0) return edge.label;
  const side = (table: string, columns: string[]) => `${names.get(table) ?? table}.${columns.join(", ")}`;
  return `${side(edge.source_table, edge.source_columns)} → ${side(edge.target_table, edge.target_columns)}`;
}

type Props = { diagram: ErDiagram; table: ErNode; onSelect: (id: string | null) => void };

export function TableDetails({ diagram, table, onSelect }: Props) {
  const names = new Map(diagram.nodes.map((node) => [node.id, node.table_name]));
  const relations = relationsOf(diagram, table.id);

  return (
    <section className={`${ui.card} ${styles.details}`} aria-label="Table details">
      <div className={styles.detailsHeader}>
        <h2 className={styles.detailsTitle}>{table.table_name}</h2>
        <button className={ui.ghost} onClick={() => onSelect(null)}>Close</button>
      </div>
      <span className={ui.hint}>Schema {table.schema_name}</span>
      <h3 className={styles.subtitle}>Columns</h3>
      <ul className={`${ui.plainList} ${styles.columns}`}>
        {table.columns.map((column) => (
          <li key={column.name}>
            <span className={`${ui.mono} ${styles.columnName}`}>{column.name}</span>
            <span className={ui.hint}>
              {column.data_type}
              {column.is_nullable ? "" : " · required"}
            </span>
            <KeyTags column={column} />
          </li>
        ))}
      </ul>
      <h3 className={styles.subtitle}>Relations</h3>
      {relations.length === 0 ? (
        <span className={ui.hint}>No relations.</span>
      ) : (
        <ul className={`${ui.plainList} ${styles.relations}`}>
          {relations.map(({ edge, otherTable, isOutgoing }) => (
            <li key={edge.id}>
              <span className={ui.hint}>{isOutgoing ? "References" : "Referenced by"}</span>
              <button className={styles.link} onClick={() => onSelect(otherTable)}>
                {names.get(otherTable) ?? otherTable}
              </button>
              <span className={`${ui.mono} ${styles.columnName}`}>{relationText(edge, names)}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
