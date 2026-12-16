"use client";

import Link from "next/link";
import { useId, useState } from "react";
import { api, type HistoryItem } from "@/lib/api";
import { describeError, describeFailure, type ErrorText } from "@/lib/errors";
import { useLoad } from "@/lib/use-load";
import { SOURCE_LABELS, STATUS_LABELS, formatDuration, oneLine } from "@/lib/format";
import { useToast } from "@/components/shell/toast";
import { Chevron, ErrorCard } from "@/components/ui/ui";
import { UsageLine, ValidationList } from "@/components/ui/run-details";
import styles from "./history-view.module.css";
import ui from "@/components/ui/ui.module.css";

const COLUMN_COUNT = 5;

type RowProps = { item: HistoryItem; isOpen: boolean; onToggle: () => void };

export function HistoryRow({ item, isOpen, onToggle }: RowProps) {
  const detailsId = useId();
  const [isSaveFormOpen, setIsSaveFormOpen] = useState(false);
  const isSucceeded = item.status === "succeeded";
  const title = item.question ?? oneLine(item.sql_text);

  return (
    <>
      <tr>
        <td className={styles.titleCell}>
          <button className={styles.toggle} aria-expanded={isOpen} aria-controls={detailsId} onClick={onToggle}>
            <Chevron isOpen={isOpen} />
            <span className={ui.runTitle} title={title}>{title}</span>
          </button>
        </td>
        <td><span className={`${ui.tag} ${ui.tagNeutral}`}>{SOURCE_LABELS[item.source]}</span></td>
        <td><span className={`${ui.tag} ${isSucceeded ? "" : ui.tagBad}`}>{STATUS_LABELS[item.status]}</span></td>
        <td className={styles.number}>{formatDuration(item.duration_ms)}</td>
        <td>
          <div className={styles.actions}>
            <Link className={ui.ghost} href={`/workspace?history=${item.query_history_id}`}>Open</Link>
            {isSucceeded && (
              <button
                className={ui.ghost}
                aria-expanded={isSaveFormOpen}
                onClick={() => setIsSaveFormOpen(!isSaveFormOpen)}
              >
                Save as example
              </button>
            )}
          </div>
        </td>
      </tr>
      {isSaveFormOpen && (
        <tr><td colSpan={COLUMN_COUNT}><SaveExampleForm item={item} onDone={() => setIsSaveFormOpen(false)} /></td></tr>
      )}
      {isOpen && <tr id={detailsId}><td colSpan={COLUMN_COUNT}><HistoryDetails id={item.query_history_id} /></td></tr>}
    </>
  );
}

function SaveExampleForm({ item, onDone }: { item: HistoryItem; onDone: () => void }) {
  const showToast = useToast();
  const [question, setQuestion] = useState(item.question ?? "");
  const [error, setError] = useState<ErrorText | null>(null);
  const [isSaving, setIsSaving] = useState(false);
  const inputId = useId();

  async function save() {
    setIsSaving(true);
    try {
      await api.saveExample(item.query_history_id, question.trim());
      showToast("Saved as an example.");
      onDone();
    } catch (failure) {
      setError(describeFailure(failure));
      setIsSaving(false);
    }
  }

  return (
    <form
      className={styles.save}
      onSubmit={(event) => {
        event.preventDefault();
        void save();
      }}
    >
      <label htmlFor={inputId}>Example question</label>
      <div className={ui.row}>
        <input
          id={inputId}
          className={ui.input}
          value={question}
          placeholder="The question this SQL answers"
          onChange={(event) => setQuestion(event.target.value)}
        />
        <button className={ui.button} disabled={isSaving || !question.trim()}>Save</button>
        <button type="button" className={ui.ghost} onClick={onDone}>Cancel</button>
      </div>
      {error && <ErrorCard error={error} />}
    </form>
  );
}

function HistoryDetails({ id }: { id: number }) {
  const { data: detail, error, retry } = useLoad(String(id), () => api.historyDetail(id));

  if (error) return <ErrorCard error={error} onRetry={retry} />;
  if (!detail) return <span className={ui.hint}>Loading details…</span>;
  const run = detail.agent_run;
  return (
    <div className={styles.detail}>
      {detail.error_code && (
        <ErrorCard error={{ ...describeError(detail.error_code, detail.error_message ?? ""), action: undefined }} />
      )}
      <pre className={ui.code}>{detail.sql_text}</pre>
      {detail.validations.length > 0 && <ValidationList validations={detail.validations} className={styles.checks} />}
      {run && <UsageLine usage={run} />}
    </div>
  );
}
