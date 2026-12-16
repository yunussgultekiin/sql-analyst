"use client";

import { useState } from "react";
import { formatCell } from "@/lib/format";
import { FIRST_PAGE, PAGE_SIZE, pageWindow } from "@/lib/pagination";
import type { QueryRun } from "@/lib/api";
import { PaginationBar } from "@/components/ui/pagination-bar";
import styles from "./result-table.module.css";
import ui from "@/components/ui/ui.module.css";

export function ResultTable({ result }: { result: QueryRun }) {
  const [requestedPage, setRequestedPage] = useState(FIRST_PAGE);
  const shownPage = pageWindow(result.rows.length, requestedPage);
  const visibleRows = result.rows.slice(shownPage.start, shownPage.end);
  const measures = (result.analysis?.columns ?? []).map((column) => column.role === "measure");

  return (
    <div className={ui.tableFrame}>
      <div className={`${ui.tableScroll} ${styles.scroll}`}>
        <table className={`${ui.table} ${styles.table}`}>
          <thead><tr>{result.columns.map((column) => <th key={column.name}>{column.name}</th>)}</tr></thead>
          <tbody>
            {visibleRows.map((row, index) => (
              <tr key={shownPage.start + index}>
                {row.map((cell, cellIndex) => (
                  <td key={cellIndex} className={cell === null ? styles.empty : undefined}>
                    {formatCell(cell, measures[cellIndex] ?? false)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <PaginationBar
        page={shownPage.page}
        pageCount={shownPage.pageCount}
        summary={`Page ${shownPage.page} of ${shownPage.pageCount} · ${PAGE_SIZE} rows per page`}
        onChange={setRequestedPage}
      />
    </div>
  );
}
