"use client";

import { useState } from "react";
import type { Connection } from "@/lib/api";
import { ConnectionForm } from "./connection-form";
import { SCHEMA_STATUS_LABELS, schemaStatus, tableCountText, useConnections } from "./connection-provider";
import { ConnectionSummary } from "./connection-summary";
import { DeleteDialog } from "./delete-dialog";
import { useToast } from "@/components/shell/toast";
import { ErrorCard } from "@/components/ui/ui";
import styles from "./connections-view.module.css";
import ui from "@/components/ui/ui.module.css";

type Panel = { mode: "summary" | "edit"; id: number } | { mode: "new" };
type ShownPanel = { mode: "summary" | "edit"; connection: Connection } | { mode: "new" } | null;

function resolvePanel(panel: Panel | null, connections: Connection[], fallback: Connection | null): ShownPanel {
  if (panel?.mode === "new") return panel;
  const chosen = panel && connections.find((item) => item.connection_id === panel.id);
  if (panel && chosen) return { mode: panel.mode, connection: chosen };
  return fallback ? { mode: "summary", connection: fallback } : null;
}

export function ConnectionsView() {
  const { connections, active, loading, error, selectConnection, reload, prepareAi } = useConnections();
  const showToast = useToast();
  const [panel, setPanel] = useState<Panel | null>(null);
  const [deleting, setDeleting] = useState<Connection | null>(null);
  const fallback = active ?? connections[0] ?? null;
  const isEmpty = !loading && !error && connections.length === 0;
  const shown = isEmpty ? { mode: "new" as const } : resolvePanel(panel, connections, fallback);
  const shownId = shown && shown.mode !== "new" ? shown.connection.connection_id : null;

  const isChosen = panel !== null;

  async function finishSave(saved: Connection) {
    const isNew = shown?.mode === "new";
    setPanel({ mode: "summary", id: saved.connection_id });
    showToast("Connection saved");
    void prepareAi(saved.connection_id);
    await reload();
    if (isNew) selectConnection(saved.connection_id);
  }

  async function finishDelete() {
    setDeleting(null);
    setPanel(null);
    showToast("Connection deleted");
    await reload();
  }

  function renderPanel() {
    if (!shown) return loading && <span className={ui.hint}>Loading connections…</span>;
    if (shown.mode === "summary")
      return (
        <ConnectionSummary
          key={shown.connection.connection_id}
          connection={shown.connection}
          focusTitle={isChosen}
          onEdit={() => setPanel({ mode: "edit", id: shown.connection.connection_id })}
          onDelete={() => setDeleting(shown.connection)}
        />
      );
    const connection = shown.mode === "edit" ? shown.connection : null;
    const back = connection ?? fallback;
    const closeForm = () => back && setPanel({ mode: "summary", id: back.connection_id });
    return (
      <ConnectionForm
        key={connection?.connection_id ?? "new"}
        connection={connection}
        focusTitle={isChosen}
        onSaved={finishSave}
        onCancel={isEmpty ? undefined : closeForm}
      />
    );
  }

  return (
    <div className={ui.page}>
      <div className={styles.header}>
        <h1 className={ui.title}>Connections</h1>
        {connections.length > 0 && (
          <button className={ui.ghost} onClick={() => setPanel({ mode: "new" })}>New connection</button>
        )}
      </div>
      {error && <ErrorCard error={error} onRetry={() => void reload()} />}
      {isEmpty && (
        <p className={styles.intro}>
          Add a database to start. Then write SQL, or ask a question in Turkish or English.
        </p>
      )}
      <div className={styles.body}>
        {connections.length > 0 && (
          <ul className={`${ui.plainList} ${styles.list}`} aria-label="Saved connections">
            {connections.map((item) => (
              <ConnectionCard
                key={item.connection_id}
                connection={item}
                isOpen={item.connection_id === shownId}
                onOpen={() => setPanel({ mode: "summary", id: item.connection_id })}
              />
            ))}
          </ul>
        )}
        {renderPanel()}
      </div>
      {deleting && <DeleteDialog connection={deleting} onClose={() => setDeleting(null)} onDeleted={finishDelete} />}
    </div>
  );
}

type CardProps = { connection: Connection; isOpen: boolean; onOpen: () => void };

function ConnectionCard({ connection, isOpen, onOpen }: CardProps) {
  const { schemaStates, engineName } = useConnections();
  const status = schemaStatus(connection, schemaStates);
  const tableCount = tableCountText(connection, status);

  return (
    <li>
      <button className={styles.card} aria-current={isOpen ? "true" : undefined} onClick={onOpen}>
        <span className={styles.cardHead}>
          <strong className={styles.cardName}>{connection.name}</strong>
          <span className={`${ui.tag} ${ui.tagNeutral}`}>{engineName(connection.database_type)}</span>
        </span>
        <span className={styles.cardLine}>Database: {connection.database_name}</span>
        {connection.username && <span className={styles.cardLine}>User: {connection.username}</span>}
        <span className={ui.hint}>
          <span className={status === "failed" ? ui.textWarn : undefined}>{SCHEMA_STATUS_LABELS[status]}</span>
          {tableCount && ` · ${tableCount}`}
        </span>
      </button>
    </li>
  );
}
