import type { ReactNode } from "react";
import type { Analysis, QueryRun } from "@/lib/api";
import { formatDuration, formatNumber, formatPercent } from "@/lib/format";
import { RUN_LABEL, stepLabel, type Turn } from "./session";
import { UsageLine, ValidationList } from "@/components/ui/run-details";
import styles from "./turn-view.module.css";
import ui from "@/components/ui/ui.module.css";

const ROLE_LABELS: Record<Analysis["columns"][number]["role"], string> = {
  id: "ID",
  unknown: "Unknown",
  time: "Time",
  measure: "Measure",
  label: "Label"
};

export function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <details className={styles.section}>
      <summary>{title}</summary>
      <div className={styles.body}>{children}</div>
    </details>
  );
}

export function Details({ turn, result }: { turn: Turn; result: QueryRun }) {
  const { steps, outcome } = turn.stream;
  const usage = outcome?.kind === "sql" ? outcome.usage : null;
  const columns = result.analysis?.columns ?? [];
  const times = [
    ...steps.map(({ step, durationMs }) => ({ step: stepLabel(step), durationMs })),
    { step: RUN_LABEL, durationMs: result.duration_ms }
  ];

  return (
    <Section title="Details">
      <h3>Time</h3>
      <ul className={styles.list}>
        {times.map(({ step, durationMs }) => <li key={step}>{step}: {formatDuration(durationMs)}</li>)}
      </ul>
      {usage && <UsageLine usage={usage} />}
      <h3>Checks</h3>
      <ValidationList validations={result.validations} className={styles.list} />
      {result.plan && (
        <>
          <h3>Query plan</h3>
          <pre className={ui.code}>{result.plan}</pre>
        </>
      )}
      {columns.length > 0 && (
        <>
          <h3>Columns</h3>
          <ColumnProfiles columns={columns} />
        </>
      )}
    </Section>
  );
}

function ColumnProfiles({ columns }: { columns: Analysis["columns"] }) {
  return (
    <div className={`${ui.tableFrame} ${ui.tableScroll}`}>
      <table className={ui.table}>
        <thead>
          <tr>
            <th>Column</th>
            <th>Role</th>
            <th>Empty</th>
            <th>Distinct</th>
            <th>Mean</th>
            <th>Median</th>
            <th>Outliers</th>
          </tr>
        </thead>
        <tbody>
          {columns.map((column) => (
            <tr key={column.name}>
              <td>{column.name}</td>
              <td>{ROLE_LABELS[column.role]}</td>
              <td>{formatPercent(column.null_ratio)}</td>
              <td>{formatNumber(column.distinct_count)}</td>
              <td>{formatNumber(column.mean)}</td>
              <td>{formatNumber(column.median)}</td>
              <td>{formatNumber(column.outlier_count)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
