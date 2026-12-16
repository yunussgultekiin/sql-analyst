"use client";

import { useEffect, useId, useState } from "react";
import type { QueryRun } from "@/lib/api";
import { describeError, type ErrorText } from "@/lib/errors";
import { SOURCE_LABELS, chartDataUri, formatDuration, formatNumber } from "@/lib/format";
import { RUN_LABEL, stepLabel, turnSummary, turnTitle, type Turn } from "./session";
import { ResultTable } from "./result-table";
import { Chevron, ErrorCard, RetryButton } from "@/components/ui/ui";
import { useWorkspace } from "./workspace-provider";
import { Details, Section } from "./turn-details";
import styles from "./turn-view.module.css";
import ui from "@/components/ui/ui.module.css";

const SECOND_MS = 1000;
const SECONDS_PER_MINUTE = 60;
const FIRST_STEP = "retrieve";
const RUN_STEP = "run";

export function TurnView({ turn, isLatest }: { turn: Turn; isLatest: boolean }) {
  const [toggled, setToggled] = useState<boolean | null>(null);
  const bodyId = useId();
  const isOpen = toggled ?? isLatest;
  const title = turnTitle(turn);
  const source = turn.question === null ? "manual" : "agent";

  return (
    <article className={`${ui.card} ${styles.turn}`}>
      <h2 className={styles.heading}>
        <button
          className={styles.header}
          aria-expanded={isOpen}
          aria-controls={bodyId}
          onClick={() => setToggled(!isOpen)}
        >
          <Chevron isOpen={isOpen} />
          <span className={ui.runTitle} title={title}>{title}</span>
          <span className={`${ui.tag} ${ui.tagNeutral}`}>{SOURCE_LABELS[source]}</span>
          <span className={`${ui.hint} ${styles.summary}`}>{turnSummary(turn)}</span>
        </button>
      </h2>
      <div id={bodyId} className={styles.body} hidden={!isOpen}>{isOpen && <TurnBody turn={turn} />}</div>
    </article>
  );
}

function TurnBody({ turn }: { turn: Turn }) {
  const { running, ask, change } = useWorkspace();
  const outcome = turn.stream.outcome;
  const { question, sql, result } = turn;

  if (turn.status === "running") return <Progress turn={turn} />;

  const retry = question !== null && !result ? () => void ask(question) : undefined;
  if (turn.status === "stopped")
    return (
      <>
        <span>Stopped.</span>
        <div>{retry && <RetryButton onRetry={retry} disabled={running} />}</div>
      </>
    );

  const error = turnError(turn);
  return (
    <>
      {outcome?.kind === "clarification" && (
        <div className={ui.note}>
          <strong>{outcome.question}</strong>
          <div>Write your answer below.</div>
        </div>
      )}
      {outcome?.kind === "refusal" && <div className={`${ui.note} ${ui.noteWarn}`}>{outcome.message}</div>}
      {error && <ErrorCard error={error} onRetry={retry} isRetryDisabled={running} />}
      {result?.status === "succeeded" && <Result result={result} />}
      {sql && (
        <Section title="SQL">
          <pre className={ui.code}>{sql}</pre>
          <div><button className={ui.ghost} onClick={() => change({ tab: "sql", sql })}>Edit in SQL</button></div>
        </Section>
      )}
      {result && <Details turn={turn} result={result} />}
    </>
  );
}

function turnError({ stream, result, error }: Turn): ErrorText | null {
  if (stream.outcome?.kind === "error")
    return {
      title: "The AI could not answer this question.",
      action: "Try again, or write the SQL yourself.",
      details: stream.outcome.message
    };
  if (result?.error_code) return describeError(result.error_code, result.error_message ?? "");
  return error;
}

function Progress({ turn }: { turn: Turn }) {
  const { stop } = useWorkspace();
  const [now, setNow] = useState(turn.startedAt);
  const steps = turn.stream.steps;
  const current = turn.sql ? RUN_LABEL : stepLabel(steps.at(-1)?.step ?? FIRST_STEP);
  const rows = [
    ...steps.map(({ step, running, durationMs }) => ({ key: step, label: stepLabel(step), running, durationMs })),
    ...(turn.sql ? [{ key: RUN_STEP, label: RUN_LABEL, running: true, durationMs: null }] : [])
  ];
  const seconds = Math.max(0, Math.floor((now - turn.startedAt) / SECOND_MS));
  const time = `${Math.floor(seconds / SECONDS_PER_MINUTE)}:${String(seconds % SECONDS_PER_MINUTE).padStart(2, "0")}`;

  useEffect(() => {
    const tick = () => setNow(Date.now());
    tick();
    const timer = setInterval(tick, SECOND_MS);
    return () => clearInterval(timer);
  }, []);

  return (
    <div className={styles.progress}>
      <div className={styles.current}>
        <strong role="status">{current}</strong>
        <span className={styles.time} role="timer">{time}</span>
        <button className={`${ui.ghost} ${styles.stop}`} onClick={stop}>Cancel</button>
      </div>
      {rows.length > 0 && (
        <ol className={styles.steps} aria-label="Steps">
          {rows.map(({ key, label, running, durationMs }) => (
            <li key={key} className={running ? styles.stepRunning : styles.step}>
              <span className={running ? styles.spinner : styles.check} aria-hidden="true">{running ? "" : "✓"}</span>
              <span>{label}</span>
              {durationMs !== null && <span className={styles.time}>{formatDuration(durationMs)}</span>}
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}

function Result({ result }: { result: QueryRun }) {
  const { analysis, rows } = result;
  return (
    <>
      {analysis && analysis.kpis.length > 0 && (
        <dl className={styles.kpis}>
          {analysis.kpis.map((kpi) => (
            <div key={kpi.label} className={styles.kpi}>
              <dt className={ui.hint}>{kpi.label}</dt>
              <dd className={styles.kpiValue} title={kpi.value}>{kpi.value}</dd>
              {kpi.detail && <dd className={`${ui.hint} ${styles.kpiDetail}`} title={kpi.detail}>{kpi.detail}</dd>}
            </div>
          ))}
        </dl>
      )}
      {analysis && analysis.findings.length > 0 && (
        <ul className={styles.list}>{analysis.findings.map((finding) => <li key={finding}>{finding}</li>)}</ul>
      )}
      {analysis?.chart && (
        <figure className={styles.chart}>
          <figcaption>
            <strong>{analysis.chart.title}</strong>
            {analysis.chart.note && <span className={ui.hint}>{analysis.chart.note}</span>}
          </figcaption>
          <img src={chartDataUri(analysis.chart.format, analysis.chart.content)} alt={analysis.chart.title} />
        </figure>
      )}
      {result.truncated && (
        <div className={`${ui.note} ${ui.noteWarn}`}>Only the first {formatNumber(rows.length)} rows are shown.</div>
      )}
      {rows.length > 0 ? <ResultTable result={result} /> : <span>The query worked, but no rows matched.</span>}
    </>
  );
}
