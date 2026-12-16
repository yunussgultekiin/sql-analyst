"use client";

import Link from "next/link";
import { useState } from "react";
import { api, type Connection } from "@/lib/api";
import { useLoad } from "@/lib/use-load";
import { formatNumber } from "@/lib/format";
import { FIRST_PAGE, PAGE_SIZE, pageCount, pageOffset } from "@/lib/pagination";
import { ConnectionGate } from "@/components/connections/connection-gate";
import { PaginationBar } from "@/components/ui/pagination-bar";
import { ErrorCard } from "@/components/ui/ui";
import { HistoryRow } from "./history-row";
import styles from "./history-view.module.css";
import ui from "@/components/ui/ui.module.css";

export function HistoryView() {
  return (
    <div className={ui.page}>
      <h1 className={ui.title}>History</h1>
      <ConnectionGate>{(connection) => <HistoryList connection={connection} />}</ConnectionGate>
    </div>
  );
}

function HistoryList({ connection }: { connection: Connection }) {
  const connectionId = connection.connection_id;
  const [page, setPage] = useState(FIRST_PAGE);
  const [openId, setOpenId] = useState<number | null>(null);
  const { data: loaded, error, retry } = useLoad(
    `${connectionId}-${page}`,
    () => api.history(connectionId, PAGE_SIZE, pageOffset(page))
  );

  if (error) return <ErrorCard error={error} onRetry={retry} />;
  if (!loaded) return <span className={ui.hint}>Loading history…</span>;
  if (loaded.total === 0)
    return <div className={ui.note}>No queries yet. Run one in the <Link href="/workspace">Workspace</Link>.</div>;
  return (
    <div className={ui.tableFrame}>
      <div className={ui.tableScroll}>
        <table className={`${ui.table} ${styles.table}`}>
          <thead>
            <tr>
              <th>Question or SQL</th>
              <th>Source</th>
              <th>Status</th>
              <th>Duration</th>
              <th><span className={ui.visuallyHidden}>Actions</span></th>
            </tr>
          </thead>
          <tbody>
            {loaded.items.map((item) => (
              <HistoryRow
                key={item.query_history_id}
                item={item}
                isOpen={openId === item.query_history_id}
                onToggle={() => setOpenId(openId === item.query_history_id ? null : item.query_history_id)}
              />
            ))}
          </tbody>
        </table>
      </div>
      <PaginationBar
        page={page}
        pageCount={pageCount(loaded.total)}
        summary={`${formatNumber(loaded.total)} queries · ${PAGE_SIZE} per page`}
        onChange={setPage}
      />
    </div>
  );
}
