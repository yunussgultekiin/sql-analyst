"use client";

import type { Connection } from "@/lib/api";
import { SQLITE_CODE, initialFields, toSettings } from "./connection-fields";
import { EMPTY_VALUE, formatDateTime } from "@/lib/format";
import {
  NOT_PREPARED,
  SCHEMA_STATUS_LABELS,
  schemaStatus,
  tableCountText,
  useConnections,
  type SchemaStatus
} from "./connection-provider";
import { connectedText, useConnectionTest } from "./use-connection-test";
import { ErrorCard, focusOnMount } from "@/components/ui/ui";
import styles from "./connection-summary.module.css";
import ui from "@/components/ui/ui.module.css";

const STATUS_COLORS: Partial<Record<SchemaStatus, string>> = { ready: ui.textOk, failed: ui.textWarn };
const SUMMARY_TITLE_ID = "connection-summary-title";

type Props = { connection: Connection; focusTitle: boolean; onEdit: () => void; onDelete: () => void };

type Detail = { label: string; value: string };

function details(connection: Connection, engine: string, tableCount: string): Detail[] {
  const prepared = connection.ai_prepared_at ? formatDateTime(connection.ai_prepared_at) : "Not yet";
  const location: Detail[] =
    connection.database_type === SQLITE_CODE
      ? [{ label: "File", value: connection.database_name }]
      : [
          { label: "Server", value: `${connection.host}:${connection.port}` },
          { label: "Database", value: connection.database_name },
          { label: "User", value: connection.username ?? EMPTY_VALUE }
        ];
  return [
    { label: "Engine", value: engine },
    ...location,
    { label: "Tables", value: tableCount },
    { label: "AI prepared", value: prepared }
  ];
}

export function ConnectionSummary({ connection, focusTitle, onEdit, onDelete }: Props) {
  const { schemaStates, engineName, prepareAi } = useConnections();
  const { isTesting, failure, success, test } = useConnectionTest();
  const preparation = schemaStates[connection.connection_id];
  const status = schemaStatus(connection, schemaStates);
  const isPreparing = status === "preparing";
  const tableCount = tableCountText(connection, status) ?? NOT_PREPARED;
  const rows = details(connection, engineName(connection.database_type), tableCount);

  function testSaved() {
    const settings = toSettings(initialFields(connection), connection.port?.toString() ?? "");
    void test({ ...settings, connection_id: connection.connection_id });
  }

  return (
    <section className={`${ui.card} ${styles.panel}`} aria-labelledby={SUMMARY_TITLE_ID}>
      <h2 ref={focusTitle ? focusOnMount : undefined} id={SUMMARY_TITLE_ID} className={ui.heading} tabIndex={-1}>
        {connection.name}
      </h2>
      <dl className={styles.details}>
        {rows.map(({ label, value }) => (
          <div key={label} className={styles.detail}>
            <dt className={ui.hint}>{label}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
      <p role="status" className={`${styles.status} ${STATUS_COLORS[status] ?? ui.hint}`}>
        {SCHEMA_STATUS_LABELS[status]}
      </p>
      {preparation?.status === "failed" && <ErrorCard error={preparation.error} />}
      {failure && <ErrorCard error={failure} />}
      <div role="status" className={`${ui.textOk} ${styles.success}`}>{connectedText(success)}</div>
      <div className={ui.row}>
        <button className={ui.ghost} onClick={onEdit}>Edit</button>
        <button className={ui.ghost} disabled={isTesting} onClick={testSaved}>
          {isTesting ? "Testing…" : "Test connection"}
        </button>
        <button className={ui.ghost} disabled={isPreparing} onClick={() => void prepareAi(connection.connection_id)}>
          {isPreparing ? "Preparing…" : "Prepare AI again"}
        </button>
        <button className={`${ui.danger} ${styles.delete}`} onClick={onDelete}>Delete</button>
      </div>
    </section>
  );
}
