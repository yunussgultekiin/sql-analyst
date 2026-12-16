"use client";

import type { OnMount } from "@monaco-editor/react";
import dynamic from "next/dynamic";
import type { KeyboardEvent, Ref } from "react";
import { useAgentStatus } from "@/components/shell/agent-status-provider";
import { useWorkspace } from "./workspace-provider";
import styles from "./workspace.module.css";
import ui from "@/components/ui/ui.module.css";

const SqlEditor = dynamic(() => import("./sql-editor"), {
  ssr: false,
  loading: () => <span className={ui.hint}>Loading editor…</span>
});

const ASK_HINT = "Enter to send, Shift+Enter for a new line";
const OFFLINE_HINT = "The model is offline. You can still use the SQL tab.";
const RUN_HINT = "Ctrl+Enter to run";

export function QuestionBox({ input }: { input: Ref<HTMLTextAreaElement> }) {
  const { session, running, ask, change } = useWorkspace();
  const agent = useAgentStatus();
  const { question, turns } = session;
  const last = turns.at(-1);
  const isOffline = agent?.available === false;
  const canAsk = !running && !isOffline && question.trim() !== "";

  function submitOnEnter(event: KeyboardEvent) {
    if (event.key !== "Enter" || event.shiftKey || event.nativeEvent.isComposing) return;
    event.preventDefault();
    if (canAsk) void ask(question.trim());
  }

  function placeholder() {
    if (last?.stream.outcome?.kind === "clarification") return "Write your answer…";
    return turns.some((turn) => turn.question) ? "Ask a follow-up…" : "Ask a question in Turkish or English…";
  }

  return (
    <>
      <textarea
        ref={input}
        className={`${ui.input} ${styles.input}`}
        aria-label="Question"
        placeholder={placeholder()}
        value={question}
        onChange={(event) => change({ question: event.target.value })}
        onKeyDown={submitOnEnter}
      />
      <div className={styles.actions}>
        <span role="status" className={isOffline ? `${ui.textWarn} ${styles.warn}` : ui.hint}>
          {isOffline ? OFFLINE_HINT : ASK_HINT}
        </span>
        <button className={ui.button} disabled={!canAsk} onClick={() => void ask(question.trim())}>Ask</button>
      </div>
    </>
  );
}

export function SqlBox({ onMount }: { onMount: OnMount }) {
  const { session, running, runSql, change } = useWorkspace();
  const canRun = !running && session.sql.trim() !== "";

  function runOnShortcut(event: KeyboardEvent) {
    if (event.key !== "Enter" || !(event.ctrlKey || event.metaKey)) return;
    event.preventDefault();
    event.stopPropagation();
    if (canRun) void runSql(session.sql);
  }

  return (
    <div className={styles.sql} onKeyDownCapture={runOnShortcut}>
      <div className={styles.editor}>
        <SqlEditor value={session.sql} onChange={(sql) => change({ sql })} onMount={onMount} />
      </div>
      <div className={styles.actions}>
        <span className={ui.hint}>{RUN_HINT}</span>
        <button className={ui.button} disabled={!canRun} onClick={() => void runSql(session.sql)}>Run</button>
      </div>
    </div>
  );
}
